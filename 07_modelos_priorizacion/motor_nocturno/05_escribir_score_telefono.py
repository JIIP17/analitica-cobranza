# =============================================================================
# 05_escribir_score_telefono.py — score de cada teléfono de CARTERA_B y Cartera_C en Crm_Sistema (telefono.Score) (TAREA-076, plan C)
# -----------------------------------------------------------------------------
# Analista (2026-11-05): «que de frente se escriba en la base de datos el score y que cuando mi equipo ejecute el master o el
# run, de frente descargue ese score y ya, no necesita correr nada». El administrador de Crm_Sistema confirmó que nadie usa
# telefono.Score. Lo corre correr_prioridades_noche.py después del 04 (CARTERA_B y Cartera_C). Si falla, la noche igual queda OK.
# TAREA-090 B' (Analista 2026-11-24): también Cartera_A (CARTERA_A, 57): lo corre CARTERA_A_TEL del lanzador con --carpeta (la carpeta
# exacta de la noche). Cartera_A no publica ranking en archivo (cartera chica).
# Ronda 3 (Revision-090-12/13/14/19/20, vale para las 3 carteras):
#   · los valores actuales se leen de la PRINCIPAL (usuario de escritura), no de la réplica: lo que cambia, el respaldo y el
#     ranking que se publica salen del mismo dato que luego se escribe (la réplica puede ir atrasada en cualquier sentido);
#   · si la escritura falla, solo se restauran los lotes que de verdad se intentaron, y solo las filas que todavía tienen
#     NUESTRO valor; si otro escribió encima, ese valor se deja y se anota para conciliar (código 8);
#   · si falla solo el resumen .json después de una escritura verificada, el 05 termina bien (los datos sí quedaron);
#   · --carpeta solo con CARTERA_A como única cartera.
# Cartera_C (Analista 2026-11-05: «comprobar con cartera_c también y ya poner ambos»): ~N M teléfonos; la 1.ª vez se
# escriben todos y después solo los que cambian. telefono es MyISAM: cada lote bloquea la tabla mientras dura.
# Un deudor que está en las dos carteras queda con el valor de la que corre al final (la noche: CARTERA_B).
#
# Qué escribe: por idTelefono, el resultado del 03 de esa noche (telefono_manejo_scoring_tel.csv de la carpeta del día):
#   con Rank   -> Score = 1,000,000 + round(Score_Numero × 10) × 100 + (100 − Rank)      (Rank 1..99; >99 queda en 99)
#   sin Rank   -> Score = 0   (el 03 dice «no marcar»: en espera o no es celular)
#   El 1,000,000 separa nuestros valores de los viejos de Crm_Sistema (1 a 17). De vuelta: Score_Numero = ((S−1e6)//100)/10,
#   Rank = 100 − (S−1e6) % 100. Así el equipo recupera el mismo Rank del 03, empates incluidos.
# Mismo esquema seguro que el 04:
#   1. solo CARTERA_B, CARTERA_C o CARTERA_A, campaña única del mes y archivo del 03 de menos de 12 h;
#   2. solo teléfonos de deudores de esa campaña; solo los que cambian (TAREA-077: Rank distinto o score ±1 punto);
#   3. respaldo (idTelefono, Score anterior) en la carpeta del día antes de tocar nada (TAREA-079: se borra si la escritura
#      y la verificación salen bien; la vista previa solo se deja en seco);
#   4. solo «UPDATE telefono SET Score = CASE idTelefono ... WHERE idTelefono IN (...)» (cualquier otra se rechaza),
#      por lotes; con --pausa (de día) espera entre lotes (telefono es MyISAM);
#   5. verifica leyendo con el usuario de escritura; si algo no cuadra, restaura desde el respaldo.
#   6. TAREA-079: en Cartera_C deja el ranking para el equipo (ranking_19_<campaña>.npz junto a la base del mes):
#      lo que quedó en telefono.Score de cada teléfono de la campaña. Solo si escribió bien o no había nada que
#      escribir; en seco, no. Si no se puede dejar, solo avisa (el equipo lo lee de la BD, más lento).
# Usuario de escritura: el mismo .env del 04 (DB_ESCRITURA_*). Permiso que necesita (pedido al DBA):
#   GRANT SELECT (idTelefono, Deudor_id, Score), UPDATE (Score) ON bd_crm.telefono TO 'cartera_a_escritura'@'%';
# Sin EMPRESA_ESCRIBIR_SCORE_TELEFONO=si en el .env corre EN SECO: arma todo y deja la vista previa, sin escribir.
#
# Uso: python 05_escribir_score_telefono.py CARTERA_B|CARTERA_C|CARTERA_A [--pausa 0.2] [--seco] [--solo-ranking] [--carpeta RUTA]
#   --solo-ranking (TAREA-079): no escribe en la BD; solo deja el ranking para el equipo con lo que HOY tiene
#   telefono.Score (p. ej. si una noche no lo dejó, o el día que se instala). Lee la BD (~3-4 min en Cartera_C).
# Códigos: 0 ok · 1 error · 3 no hay qué escribir · 6 falló la escritura (se restauró) · 7 falló también la restauración
#          · 8 falló la escritura y se restauró, pero otro proceso cambió filas nuestras: se dejaron y hay que conciliar.
# =============================================================================
import argparse
import importlib
import json
import os
import sys
import time
from datetime import datetime

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
e04 = importlib.import_module("04_escribir_prioridades")   # mismo .env, motores, campaña del mes y carpeta del día
cfgmod = e04.cfgmod
log = e04.log
NoHayQueEscribir = e04.NoHayQueEscribir

CARTERAS_SCORE_TEL = ("CARTERA_B", "CARTERA_C", "CARTERA_A")   # CARTERA_A: TAREA-090 B'
AVANCE_CADA = 200                    # lotes entre mensajes de avance (Cartera_C: N lotes de escritura)
BASE = 1_000_000
RANK_MAX = 99
LOTE = 500
LOTE_LECTURA = 1000
ARCHIVO_03 = "telefono_manejo_scoring_tel.csv"
# TAREA-077 (Analista 2026-11-05: «ARMARLO AHORA»): el 03 calcula el score por percentiles; si la base cambia un poco (refresco
# de lo gestionado) casi todos los teléfonos se mueven unas décimas (ANALISIS-057 B3: N M de N M; N cambian de Rank).
# Solo se reescribe un teléfono si cambia su Rank (o empieza / deja de tenerlo) o si su score se mueve 1 punto o más.
UMBRAL_DECIMAS = 10                  # 10 décimas = 1 punto de Score_Numero
# TAREA-079 (Analista 2026-11-06: «yo queria q funcionara en 40 segundos o maximo 1 minuto»): la versión del equipo tardaba
# 6-7 min en leer de la BD el telefono.Score de los N M teléfonos de Cartera_C (ANALISIS-057/058: 383-432 s). El 05
# ya tiene ese dato al terminar: lo deja en <mes>\_base_telefonos\ranking_<id cartera>_<campaña>.npz (numpy, sin
# pickle; arrays idTelefono, Score, noche y campana) y el equipo lo lee en segundos (telefonos1.py del equipo).
PUBLICAR_RANKING = ("CARTERA_C",)


def codificar(score_numero, rank):
    """Score del 03 (0-100, un decimal) y Rank -> entero para telefono.Score. Sin Rank o sin score -> 0."""
    try:
        s, r = float(score_numero), float(rank)
    except (TypeError, ValueError):
        return 0
    if pd.isna(s) or pd.isna(r) or r < 1:
        return 0
    s10 = int(round(min(max(s, 0.0), 100.0) * 10))
    return BASE + s10 * 100 + (100 - min(int(round(r)), RANK_MAX))


def decodificar(valor):
    """Entero de telefono.Score -> (Score_Numero, Rank); (None, None) si no es nuestro."""
    try:
        v = int(valor)
    except (TypeError, ValueError):
        return None, None
    if v < BASE:
        return None, None
    r = v - BASE
    return (r // 100) / 10, 100 - r % 100


def _partes(serie):
    """(es_nuestro, décimas del score, Rank) de cada valor de telefono.Score, vectorizado. Si no es nuestro: 0 y 0."""
    v = pd.to_numeric(serie, errors="coerce").fillna(0).astype("int64").to_numpy()
    nuestro = v >= BASE
    r = np.where(nuestro, v - BASE, 0)
    return nuestro, np.where(nuestro, r // 100, 0), np.where(nuestro, 100 - r % 100, 0)


def a_escribir(nuevo, actual):
    """Máscara de los teléfonos que se escriben (TAREA-077): valor distinto y además cambia el Rank, o empieza / deja de
    tener Rank, o el score se mueve UMBRAL_DECIMAS o más, o ninguno de los dos es nuestro (p. ej. 0 sobre un valor viejo)."""
    n1, s1, r1 = _partes(nuevo)
    n0, s0, r0 = _partes(actual)
    v1 = pd.to_numeric(nuevo, errors="coerce").fillna(0).astype("int64").to_numpy()
    v0 = pd.to_numeric(actual, errors="coerce").fillna(0).astype("int64").to_numpy()
    return (v1 != v0) & ((n1 != n0) | (r1 != r0) | (np.abs(s1 - s0) >= UMBRAL_DECIMAS) | (~n1 & ~n0))


def valores_03(p_csv):
    """Una fila por idTelefono con el valor a escribir. Si un teléfono sale con valores distintos, el mayor."""
    df = pd.read_csv(p_csv, dtype=str, encoding="utf-8-sig", usecols=lambda c: c in ("idTelefono", "Score_Numero", "Rank"))
    faltan = {"idTelefono", "Score_Numero", "Rank"} - set(df.columns)
    if faltan:
        raise RuntimeError(f"{os.path.basename(p_csv)} no tiene {sorted(faltan)}")
    df["idTelefono"] = pd.to_numeric(df["idTelefono"], errors="coerce")
    df = df.dropna(subset=["idTelefono"])
    df["idTelefono"] = df["idTelefono"].astype("int64")
    df["valor"] = [codificar(s, r) for s, r in zip(df["Score_Numero"], df["Rank"])]
    distintos = int(df.groupby("idTelefono")["valor"].nunique().gt(1).sum())
    out = df.groupby("idTelefono", as_index=False)["valor"].max()
    return out, distintos


def deudores_campana(motor, campana):
    d = e04.leer(motor, "SELECT DISTINCT Deudor_id FROM obligacion WHERE Campana_id = :c AND eliminado = 0", {"c": campana})
    return set(pd.to_numeric(d["Deudor_id"], errors="coerce").dropna().astype("int64"))


def leer_telefonos(motor, ids, con_deudor=True):
    """idTelefono, (Deudor_id,) Score actuales, por lotes."""
    from sqlalchemy import bindparam, text
    cols = "idTelefono, Deudor_id, Score" if con_deudor else "idTelefono, Score"
    q = text(f"SELECT {cols} FROM telefono WHERE idTelefono IN :ids").bindparams(bindparam("ids", expanding=True))
    partes = []
    ids = [int(x) for x in ids]
    t0 = time.perf_counter()
    with motor.connect() as con:
        for k, i in enumerate(range(0, len(ids), LOTE_LECTURA), 1):
            partes.append(pd.read_sql(q, con, params={"ids": ids[i:i + LOTE_LECTURA]}))
            if k % AVANCE_CADA == 0:
                log(f"   lectura de telefono: {i + LOTE_LECTURA:,} de {len(ids):,} ({time.perf_counter() - t0:.0f} s)")
    cols_l = cols.split(", ")
    df = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=cols_l)
    for c in cols_l:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype("int64")
    return df


def ejecutar(con, sql, params):
    """Solo deja pasar UPDATE de telefono.Score por idTelefono."""
    from sqlalchemy import text
    s = " ".join(sql.split())
    if not (s.startswith("UPDATE telefono SET Score = CASE idTelefono ") and " WHERE idTelefono IN (" in s) \
            or e04._PROHIBIDAS.search(s) or ";" in s or s.count(" SET ") != 1:
        raise PermissionError("Sentencia rechazada: solo se permite actualizar telefono.Score por idTelefono")
    return con.execute(text(sql), params).rowcount


def _sentencia(n):
    whens = " ".join(f"WHEN :t{j} THEN :v{j}" for j in range(n))
    ins = ", ".join(f":t{j}" for j in range(n))
    return f"UPDATE telefono SET Score = CASE idTelefono {whens} END WHERE idTelefono IN ({ins})"


def _por_lotes(con, filas, pausa, lote=LOTE, intentados=None):
    """filas: lista de (idTelefono, valor). Devuelve filas actualizadas. TAREA-090 r3 (Revision-090-13): si se pasa la lista
    `intentados`, se le agregan los idTelefono de cada lote ANTES de mandarlo (un lote que falla puede quedar a medias:
    telefono es MyISAM, sin vuelta atrás)."""
    total, t0 = 0, time.perf_counter()
    for k, i in enumerate(range(0, len(filas), lote), 1):
        parte = filas[i:i + lote]
        if intentados is not None:
            intentados.extend(int(t) for t, _ in parte)
        params = {}
        for j, (t, v) in enumerate(parte):
            params[f"t{j}"], params[f"v{j}"] = int(t), int(v)
        total += ejecutar(con, _sentencia(len(parte)), params)
        if pausa:
            time.sleep(pausa)
        if k % AVANCE_CADA == 0:
            log(f"   escritura: {min(i + lote, len(filas)):,} de {len(filas):,} ({time.perf_counter() - t0:.0f} s)")
    return total


def borrar_respaldo(p_resp):
    """TAREA-079: borra el respaldo de una escritura que salió bien y verificada (igual que el 04). Si no se puede
    borrar (p. ej. OneDrive lo tiene tomado), lo deja y lo dice: no es un error."""
    try:
        os.remove(p_resp)
        return "borrado (escritura verificada)"
    except OSError as e:
        return f"{os.path.basename(p_resp)} (no se pudo borrar: {e})"


def publicar_ranking(nombre, cfg, carpeta, campana, m, cambia, hoy):
    """TAREA-079: deja el ranking para el equipo junto a la base del mes (<mes>\\_base_telefonos de la carpeta del
    día): por cada teléfono de la campaña, el valor que quedó en telefono.Score (el escrito si cambió; si no, el que
    ya tenía). Se escribe a un .tmp y se renombra, así nadie ve un archivo a medias. Devuelve la ruta, o None si la
    cartera no publica o si algo falla (solo avisa: lo escrito en la BD ya quedó bien)."""
    if nombre not in PUBLICAR_RANKING:
        return None
    try:
        destino = os.path.join(os.path.dirname(os.path.abspath(carpeta)), "_base_telefonos")
        os.makedirs(destino, exist_ok=True)
        final = (m.drop_duplicates("idTelefono").set_index("idTelefono")["Score"]
                 .fillna(0).astype("int64"))
        if len(cambia):
            final.loc[cambia["idTelefono"].to_numpy()] = cambia["valor"].to_numpy(dtype="int64")
        p = os.path.join(destino, f"ranking_{cfg['id_cartera']}_{int(campana)}.npz")
        tmp = p + ".tmp"
        with open(tmp, "wb") as fh:
            np.savez_compressed(fh, idTelefono=final.index.to_numpy(dtype="int64"), Score=final.to_numpy(dtype="int64"),
                                noche=np.array([f"{hoy:%Y-%m-%d}"]), campana=np.array([int(campana)], dtype="int64"))
        os.replace(tmp, p)
        log(f"{nombre}: ranking para el equipo: {os.path.basename(p)} · {len(final):,} teléfonos "
            f"({int((final >= BASE).sum()):,} con Rank) · {os.path.getsize(p) / 1e6:.1f} MB")
        return p
    except Exception as e:
        log(f"{nombre}: [Aviso] no se pudo dejar el ranking para el equipo ({type(e).__name__}: {e}); "
            f"el equipo lo leerá de la BD (más lento).")
        return None


def correr(nombre, pausa, seco, hoy=None, lectura=None, escritura=None, solo_ranking=False, carpeta=None):
    hoy = hoy or datetime.now()
    if nombre not in CARTERAS_SCORE_TEL:
        raise NoHayQueEscribir(f"{nombre} no escribe score de teléfonos (solo {', '.join(CARTERAS_SCORE_TEL)})")
    cfg = cfgmod.CARTERAS[nombre]
    lectura = lectura or e04.motor_lectura()
    carpeta = carpeta or e04.carpeta_del_dia(cfg, nombre, hoy)   # TAREA-090 r2 (Revision-090-10): exacta si viene
    p03 = os.path.join(carpeta, ARCHIVO_03) if carpeta else None
    if not p03 or not os.path.isfile(p03):
        raise NoHayQueEscribir(f"no está {ARCHIVO_03} en la carpeta del día ({carpeta or 'sin carpeta'}): ¿corrió el 03?")
    edad_h = (time.time() - os.path.getmtime(p03)) / 3600
    if edad_h > e04.HORAS_SCORING_VALIDO and not solo_ranking:   # --solo-ranking no escribe: el 03 solo da la lista
        raise NoHayQueEscribir(f"{ARCHIVO_03} tiene {edad_h:.0f} h (máximo {e04.HORAS_SCORING_VALIDO} h)")
    campana, nombre_camp = e04.campana_del_mes(lectura, cfg["id_cartera"], hoy)
    nuevos, distintos = valores_03(p03)
    # TAREA-090 r3 (Revision-090-12/14): el valor actual de cada teléfono, de la PRINCIPAL. Antes salía de la réplica y, si iba
    # atrasada, el 05 podía decir «ya está al día» con la principal distinta, o publicar un ranking que no era el final.
    # El usuario de escritura puede leer idTelefono, Deudor_id y Score (TAREA-076). Mismo tiempo que antes, otra base.
    escritura = escritura or e04.motor_escritura()
    actual = leer_telefonos(escritura, nuevos["idTelefono"])
    deud = deudores_campana(lectura, campana)
    m = nuevos.merge(actual, on="idTelefono", how="inner")
    no_en_bd = len(nuevos) - len(m)
    ajenos = int((~m["Deudor_id"].isin(deud)).sum())
    m = m[m["Deudor_id"].isin(deud)]
    difieren = int((m["valor"] != m["Score"]).sum())
    cambia = m[a_escribir(m["valor"], m["Score"])]
    con_rank = int((m["valor"] >= BASE).sum())
    log(f"{nombre} · campaña {campana} ({nombre_camp}) · {len(m):,} teléfonos de la campaña · {con_rank:,} con Rank · "
        f"{len(cambia):,} cambian ({difieren - len(cambia):,} se movieron menos de 1 punto sin cambiar de Rank: se dejan) · "
        f"{ajenos:,} de otros deudores y {no_en_bd:,} que no están en la BD (se omiten)"
        + (f" · {distintos:,} con valores distintos entre filas (se tomó el mayor)" if distintos else ""))
    if solo_ranking:
        # TAREA-079: no se escribe nada en la BD ni la vista previa; solo el ranking con lo que hay hoy en telefono.Score.
        if nombre not in PUBLICAR_RANKING:
            raise NoHayQueEscribir(f"{nombre} no deja ranking para el equipo (solo {', '.join(PUBLICAR_RANKING)})")
        p_rank = publicar_ranking(nombre, cfg, carpeta, campana, m, cambia.iloc[0:0], hoy)
        if not p_rank:
            raise RuntimeError("no se pudo dejar el ranking para el equipo")
        return {"cartera": nombre, "campana": campana, "telefonos_campana": int(len(m)), "solo_ranking": True,
                "ranking_equipo": os.path.basename(p_rank)}
    marca = f"{datetime.now():%Y%m%d_%H%M%S}"
    if seco:   # TAREA-079 (Analista: «la menor cantidad de archivos basura posible»): la vista previa solo en seco
        cambia[["idTelefono", "Score", "valor"]].rename(columns={"Score": "Score_antes", "valor": "Score_nuevo"}).to_csv(
            os.path.join(carpeta, f"score_telefono_a_escribir_{campana}_{marca}.csv"), index=False, encoding="utf-8-sig")
    resumen = {"cartera": nombre, "campana": campana, "telefonos_campana": int(len(m)), "con_rank": con_rank,
               "cambian": int(len(cambia)), "difieren": difieren, "umbral_decimas": UMBRAL_DECIMAS, "ajenos": ajenos, "no_en_bd": int(no_en_bd), "seco": bool(seco),
               "archivo_03": os.path.basename(p03), "inicio": hoy.isoformat(timespec="seconds")}
    if seco:
        log(f"{nombre}: EN SECO (falta EMPRESA_ESCRIBIR_SCORE_TELEFONO=si o se pidió --seco): no se escribe nada.")
        return resumen
    if cambia.empty:
        log(f"{nombre}: telefono.Score ya está al día: no se escribe nada.")
        resumen.update(filas_actualizadas=0, segundos=0.0)
        p_rank = publicar_ranking(nombre, cfg, carpeta, campana, m, cambia, hoy)
        resumen["ranking_equipo"] = os.path.basename(p_rank) if p_rank else None
        return resumen
    e04.esperar_ventana_supervisor()
    p_resp = os.path.join(carpeta, f"respaldo_telefono_score_{campana}_{marca}.csv")
    cambia[["idTelefono", "Score"]].to_csv(p_resp, index=False, encoding="utf-8-sig")
    filas = [(int(t), int(v)) for t, v in zip(cambia["idTelefono"], cambia["valor"])]
    t0 = time.perf_counter()
    intentados = []
    try:
        with escritura.begin() as con:
            n = _por_lotes(con, filas, pausa, intentados=intentados)
        ver = leer_telefonos(escritura, cambia["idTelefono"], con_deudor=False).merge(
            cambia[["idTelefono", "valor"]], on="idTelefono", how="right")
        mal = int((ver["Score"].fillna(-1) != ver["valor"]).sum())
        if mal:
            raise RuntimeError(f"la verificación encontró {mal} teléfonos con un Score distinto del escrito")
    except Exception as e:
        log(f"{nombre}: FALLÓ la escritura ({e}). Se restaura desde {os.path.basename(p_resp)}...")
        conflictos = restaurar(nombre, escritura, cambia, set(intentados), pausa, carpeta, campana, marca, p_resp)
        if conflictos:
            raise SystemExit(8) from e
        raise SystemExit(6) from e
    # TAREA-079: escritura y verificación OK -> el respaldo se borra (si algo falló, arriba, se queda).
    resp_txt = borrar_respaldo(p_resp)
    resumen.update(filas_actualizadas=int(n), segundos=round(time.perf_counter() - t0, 1), respaldo=resp_txt)
    p_rank = publicar_ranking(nombre, cfg, carpeta, campana, m, cambia, hoy)
    resumen["ranking_equipo"] = os.path.basename(p_rank) if p_rank else None
    try:   # TAREA-090 r3 (Revision-090-19): la escritura ya está verificada; un fallo aquí no la deshace ni la vuelve error
        with open(os.path.join(carpeta, f"escritura_score_telefono_{campana}.json"), "w", encoding="utf-8") as fh:
            json.dump(resumen, fh, ensure_ascii=False, indent=1)
    except OSError as e:
        log(f"{nombre}: [Aviso] escritura verificada, pero no se pudo guardar el resumen .json ({type(e).__name__}: {e})")
    log(f"{nombre}: telefono.Score actualizado · {n:,} filas · {resumen['segundos']} s · respaldo {resp_txt}")
    return resumen


def restaurar(nombre, escritura, cambia, intentados, pausa, carpeta, campana, marca, p_resp):
    """TAREA-090 r3 (Revision-090-13). Deshace una escritura fallida SIN pisar a nadie:
      · solo los teléfonos de los lotes que se intentaron (los que nunca se mandaron no se tocan);
      · de esos, relee la principal y devuelve a su valor anterior solo los que tienen NUESTRO valor; los que siguen con
        el anterior no hacen falta; los que tienen otro valor los escribió otro proceso: se dejan y se anotan en
        conflictos_telefono_score_<campaña>_<marca>.csv (con el anterior y el nuestro) para conciliar;
      · verifica en la principal que los restaurados quedaron con su valor anterior (si no: código 7).
    Ventana que queda: entre la relectura y el UPDATE (milisegundos) otro podría escribir; no se usa un UPDATE condicionado
    para no tocar la lista blanca de sentencias. Devuelve la cantidad de conflictos."""
    try:
        sub = cambia[cambia["idTelefono"].isin(intentados)][["idTelefono", "Score", "valor"]]
        if sub.empty:
            log(f"{nombre}: no se llegó a mandar ningún lote: no hay nada que restaurar.")
            return 0
        hoy_v = leer_telefonos(escritura, sub["idTelefono"], con_deudor=False).rename(columns={"Score": "actual"})
        sub = sub.merge(hoy_v, on="idTelefono", how="left")
        nuestros = sub[sub["actual"] == sub["valor"]]
        ajenos = sub[(sub["actual"] != sub["valor"]) & (sub["actual"] != sub["Score"])]
        if len(nuestros):
            with escritura.begin() as con:
                _por_lotes(con, [(int(t), int(s)) for t, s in zip(nuestros["idTelefono"], nuestros["Score"])], pausa)
            rv = leer_telefonos(escritura, nuestros["idTelefono"], con_deudor=False).merge(
                nuestros[["idTelefono", "Score"]].rename(columns={"Score": "antes"}), on="idTelefono", how="right")
            mal_r = int((rv["Score"].fillna(-1) != rv["antes"]).sum())
            if mal_r:
                raise RuntimeError(f"{mal_r} teléfonos no volvieron a su valor anterior")
        log(f"{nombre}: restauración verificada en la principal · {len(nuestros):,} devueltos a su valor anterior · "
            f"{len(sub) - len(nuestros) - len(ajenos):,} ya lo tenían · {len(cambia) - len(sub):,} de lotes no enviados (no se "
            f"tocan) · {len(ajenos):,} con un valor de otro proceso (se dejan)")
        if len(ajenos):
            p_c = os.path.join(carpeta, f"conflictos_telefono_score_{campana}_{marca}.csv")
            ajenos.rename(columns={"Score": "Score_antes", "valor": "Score_nuestro", "actual": "Score_actual"}).to_csv(
                p_c, index=False, encoding="utf-8-sig")
            log(f"{nombre}: [Aviso] {len(ajenos):,} teléfonos para conciliar: {os.path.basename(p_c)}")
        return len(ajenos)
    except Exception as e2:
        raise SystemExit(7) from RuntimeError(f"restauración fallida ({e2}); restaurar a mano desde {p_resp}")


def main(argv=None):
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Escribe en telefono.Score el score de teléfonos del 03 (CARTERA_B y Cartera_C).")
    ap.add_argument("carteras", nargs="+", help="CARTERA_B, CARTERA_C y/o CARTERA_A")
    ap.add_argument("--carpeta", help="carpeta exacta del día (TAREA-090: CARTERA_A_TEL la pasa); sin ella, la del día por fecha")
    ap.add_argument("--pausa", type=float, default=0.0, help="segundos entre lotes (de día)")
    ap.add_argument("--seco", action="store_true", help="arma todo y deja la vista previa, sin escribir")
    ap.add_argument("--solo-ranking", action="store_true",
                    help="no escribe en la BD: solo deja el ranking para el equipo con lo que hoy tiene telefono.Score")
    a = ap.parse_args(argv)
    if a.carpeta and [c.strip().upper() for c in a.carteras] != ["CARTERA_A"]:   # TAREA-090 r3 (Revision-090-20)
        log("--carpeta solo se acepta con CARTERA_A como única cartera (lo pasa CARTERA_A_TEL del lanzador). No se corre nada.")
        return 1
    seco = a.seco or os.getenv("EMPRESA_ESCRIBIR_SCORE_TELEFONO", "no").strip().lower() != "si"
    codigo = 0
    for nombre in [c.strip().upper() for c in a.carteras]:
        try:
            correr(nombre, a.pausa, seco, hoy=e04.fecha_noche(), solo_ranking=a.solo_ranking, carpeta=a.carpeta)
        except NoHayQueEscribir as e:
            log(f"{nombre}: no se escribe score de teléfonos: {e}")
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
