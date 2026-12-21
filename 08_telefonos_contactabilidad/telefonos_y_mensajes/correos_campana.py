# -*- coding: utf-8 -*-
"""
correos_campana.py — correos de los clientes de la campaña activa (TAREA-039, ANALISIS-006).

Se corre A MANO, cuando Analista lo decide; NO es parte del pipeline diario:
    Boton Run de VS Code: saca las carteras de CARTERAS_GLOBALES (arriba, como en master_strategy.py).
    python correos_campana.py "50"   (o "19,44"; con UNA cartera se puede agregar --salida y --scoring)

Escribe correos.csv en la ultima carpeta "Estrategia DD-MM (<id>-...)" de la cartera (o en --salida).
Una fila por obligacion y correo: TODOS los correos activos de TODOS los clientes de la campaña, tengan celular
o no, incluidos fallecidos, alarmas y pagos (los filtros los pone dashboard_masivo, pestaña "Correos").
Las columnas de cliente son las de telefono_manejo.csv (sin las de telefono) + Correo + Cuadrante_Cobranza.

telefonos1.py NO se importa ni se toca (decision de Analista, 2026-10-05): las consultas y calculos que se necesitan
estan copiados textualmente abajo, cada uno marcado. Si cambian en telefonos1.py, hay que cambiarlos aqui.
"""
import argparse
import os
import re
import sys
import time
from datetime import date

import numpy as np
import pandas as pd

from db_config import get_engine
from cartera_config import CARTERAS

# ═════════════════════════════════════════════
# CARTERAS A SACAR — se cambia aqui, como en master_strategy.py, y se corre con Run
# Una o varias separadas por coma: "50", "44", "19", "19,50,44"...
# ═════════════════════════════════════════════
CARTERAS_GLOBALES = "19,50,44"

CARTERAS_CORREO = (19, 44, 50)   # decision de Analista (2026-10-05): solo estas se pueden pedir

# Copia textual de telefonos1.py: TC_USD_SOLES y solarizar() (2026-10-05).

TC_USD_SOLES = 3.5


def solarizar(montos, monedas):
    """Convierte a soles solo las filas en dolares. Tolera 'D', 'DOLARES', 2, etc."""
    m = monedas.astype(str).str.strip().str.upper()
    es_dolar = m.str.startswith("D") | m.str.startswith("US") | m.isin(["2", "2.0"])
    return np.where(es_dolar, montos * TC_USD_SOLES, montos)


# ─────────────────────────────────────────────
# COPIAS TEXTUALES DE telefonos1.py
# ─────────────────────────────────────────────
# Copia textual de telefonos1.py: get_campanas() (2026-10-05). Si cambia alla, cambiarla aqui.
def get_campanas(carteras: tuple) -> pd.DataFrame:
    # Esta línea limpia la tupla para que SQL no falle con la coma
    filtro_sql = f"({', '.join(map(str, carteras))})"
    
    engine = get_engine()
    query = f"""
    SELECT
        ca.idCampana,
        ca.Cartera_id AS idCartera,
        c.nombre  AS Cartera,
        ca.nombre AS Mes
    FROM campana ca
    INNER JOIN cartera c ON ca.Cartera_id = c.idCartera
    WHERE ca.Cartera_id IN {filtro_sql}
      AND ca.activo    = 1
      AND ca.eliminado = 0
    """
    return pd.read_sql(query, engine)


# Copia textual de telefonos1.py: get_clientes() (2026-10-05). Si cambia alla, cambiarla aqui.
def get_clientes(campanas: tuple) -> pd.DataFrame:
    filtro_sql = f"({', '.join(map(str, campanas))})"
    
    engine = get_engine()
    query = f"""
    SELECT
        obligacion.idObligacion,
        obligacion.deudor_id,
        deudor.documento           AS Doc_Cartera,
        deudor.tipo_doc            AS Tipo_Documento,
        deudor.razon_social        AS NombreDeudor,
        deudor.PrimerNombre        AS Nombre,
        deudor.sueldo              AS Sueldo,
        obligacion.campana_id,
        obligacion.desc_campania,
        obligacion.monto_campania,
        obligacion.moneda,
        IFNULL(obligacion.dias_mora, 0) AS dias_mora,

        MAX(obligacion.Capital) AS TotalCapital,
        MAX(obligacion.deuda_total) AS TotalDeuda,
        MAX(obligacion.deuda_vencida) AS DeudaVencida,
        obligacion.IdSegmento,
        obligacion.cosecha,
        MAX(oc.FechComp)           AS FechaCompra
    FROM obligacion
    INNER JOIN deudor ON deudor.idDeudor = obligacion.Deudor_id
    LEFT JOIN obligacioncartera oc
        ON oc.NroOperacion = obligacion.nrooperacion
    WHERE obligacion.eliminado = 0
      AND obligacion.activo    = 1
      AND obligacion.campana_id IN {filtro_sql}
    GROUP BY
        obligacion.idObligacion,
        obligacion.deudor_id,
        deudor.documento,
        deudor.tipo_doc,
        deudor.razon_social,
        deudor.PrimerNombre,
        deudor.sueldo,
        obligacion.campana_id,
        obligacion.desc_campania,
        obligacion.monto_campania,
        obligacion.dias_mora,
        obligacion.IdSegmento,
        obligacion.cosecha
    """
    return pd.read_sql(query, engine)


# Copia textual de telefonos1.py: get_gestiones() (2026-10-05). Si cambia alla, cambiarla aqui.
def get_gestiones(campanas: tuple) -> pd.DataFrame:
    filtro_sql = f"({', '.join(map(str, campanas))})"
    
    engine = get_engine()
    query = f"""
    SELECT
        deudor.documento           AS Doc_Cartera,
        MIN(resultado.codigo)      AS MejorCodigo,
        SUBSTRING_INDEX(
            GROUP_CONCAT(resultado.codigo
                         ORDER BY gestion.fecha_gestion DESC),
            ',', 1
        )                          AS UltimoCodigo,
        MAX(gestion.fecha_gestion) AS FechaUltimaGestion,
        COUNT(gestion.idGestion)   AS NroGestiones
    FROM gestion
    INNER JOIN campana
        ON campana.idCampana = gestion.Campana_id
       AND campana.idCampana IN {filtro_sql}
    INNER JOIN deudor
        ON deudor.idDeudor = gestion.Deudor_id
    INNER JOIN resultado
        ON resultado.idResultado = gestion.Resultado_id
    WHERE gestion.eliminado      = 0
      AND gestion.tipogestion_id IN (1, 3, 10, 13, 14, 15)
      AND gestion.fecha_gestion  >= DATE_FORMAT(CURRENT_DATE - INTERVAL 3 MONTH, '%%Y-%%m-01')
    GROUP BY
        deudor.documento
    """
    return pd.read_sql(query, engine)


# Copia textual de telefonos1.py: get_demograficos() (2026-10-05). Si cambia alla, cambiarla aqui.
def get_demograficos(campanas: tuple) -> pd.DataFrame:
    filtro_sql = f"({', '.join(map(str, campanas))})"
    
    engine = get_engine()
    # Nota: No llamamos 'sueldo' aquí porque ya lo traes en get_clientes()
    query = f"""
    SELECT DISTINCT
        d.documento AS Doc_Cartera,
        d.cargo_trab,
        d.conyuge AS info_patrimonial,
        d.sexo,
        TIMESTAMPDIFF(YEAR, d.fecha_nacimiento, CURDATE()) AS Edad
    FROM obligacion o
    INNER JOIN deudor d ON d.idDeudor = o.Deudor_id
    WHERE o.campana_id IN {filtro_sql}
      AND d.activo = 1 
      AND d.fallecido = 0
    """
    return pd.read_sql(query, engine)


# Copia textual de telefonos1.py: get_campana_anterior() (2026-10-05). Si cambia alla, cambiarla aqui.
def get_campana_anterior(campana_actual_id):
    engine = get_engine()
    query = f"""
    SELECT ant.idCampana
    FROM campana act
    INNER JOIN campana ant
            ON ant.Cartera_id = act.Cartera_id
           AND ant.eliminado  = 0
           AND (ant.fecha_inicio < act.fecha_inicio
                OR (ant.fecha_inicio = act.fecha_inicio AND ant.idCampana < act.idCampana))
    WHERE act.idCampana = {campana_actual_id}
    ORDER BY ant.fecha_inicio DESC, ant.idCampana DESC
    LIMIT 1
    """
    res = pd.read_sql(query, engine)
    return res.iloc[0, 0] if not res.empty else None


# Copia textual de telefonos1.py: get_documentos_campana() (2026-10-05). Si cambia alla, cambiarla aqui.
def get_documentos_campana(campana_id):
    engine = get_engine()
    query = f"""
    SELECT DISTINCT d.documento
    FROM obligacion o
    INNER JOIN deudor d ON d.idDeudor = o.Deudor_id
    WHERE o.campana_id = {campana_id} AND o.eliminado = 0
    """
    s = pd.read_sql(query, engine)['documento']
    return set(s.astype(str).str.strip())


# ─────────────────────────────────────────────
# PROPIAS DE ESTE SCRIPT
# ─────────────────────────────────────────────
TIPO_INICIO_CASE = """
        CASE
            WHEN obligacion.Tipo_InicioGestion = 0 THEN 'Ilocalizado'
            WHEN obligacion.Tipo_InicioGestion = 1 THEN 'Seguimiento'
            WHEN obligacion.Tipo_InicioGestion = 2 THEN 'Prob. Pago'
            WHEN obligacion.Tipo_InicioGestion = 3 THEN 'Convenio'
            ELSE '-'
        END"""   # mismo CASE que get_telefonos() de telefonos1.py


def get_datos_obligacion(campana_id) -> pd.DataFrame:
    """Columnas de obligacion que telefonos1.py trae en la consulta de telefonos (y que aqui no hay):
    Tipo_InicioGestion, fecha_vencimiento (para anio_castigo), producto, nrooperacion y operacion."""
    engine = get_engine()
    query = f"""
    SELECT
        obligacion.idObligacion,
        {TIPO_INICIO_CASE} AS Tipo_InicioGestion,
        obligacion.fecha_vencimiento,
        obligacion.producto,
        obligacion.nrooperacion,
        obligacion.operacion
    FROM obligacion
    WHERE obligacion.campana_id = {int(campana_id)}
      AND obligacion.activo    = 1
      AND obligacion.eliminado = 0
    """
    return pd.read_sql(query, engine)


def get_correos(campana_id, lote=1000) -> pd.DataFrame:
    """Todos los correos activos de los deudores de la campaña, en lotes de `lote` deudores."""
    engine = get_engine()
    ids = pd.read_sql(f"""
        SELECT DISTINCT Deudor_id FROM obligacion
        WHERE campana_id = {int(campana_id)} AND activo = 1 AND eliminado = 0
    """, engine)["Deudor_id"].tolist()
    partes = []
    n_lotes = (len(ids) + lote - 1) // lote
    for i in range(0, len(ids), lote):
        ids_sql = ",".join(str(int(x)) for x in ids[i:i + lote])
        q = f"""
            SELECT Deudor_id AS deudor_id, idCorreo, direccion_correo AS Correo
            FROM correo
            WHERE Deudor_id IN ({ids_sql}) AND activo = 1 AND eliminado = 0
        """
        partes.append(con_reintentos(lambda: pd.read_sql(q, get_engine())))
        k = i // lote + 1
        if n_lotes > 20 and (k % 25 == 0 or k == n_lotes):
            print(f"      lote {k:,} de {n_lotes:,}", flush=True)
    df = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=["deudor_id", "idCorreo", "Correo"])
    df["Correo"] = df["Correo"].astype(str).str.strip()
    df = df[df["Correo"].ne("") & df["Correo"].str.lower().ne("nan")]
    return df.drop_duplicates()


def columnas_calculadas(df):
    """Copia textual del bloque "Columnas calculadas" de telefonos1.py main() (2026-10-05).
    Si cambia alla, cambiarlo aqui."""
    # ── Columnas calculadas ──
    df["fecha_vencimiento"] = pd.to_datetime(df["fecha_vencimiento"], errors="coerce", format="mixed", dayfirst=True)
    df["anio_castigo"] = df["fecha_vencimiento"].dt.year

    # ── BASE DE SEGMENTACION (columna paralela, NO reemplaza ningun monto real) ──
    # Cada cartera se segmenta por lo que de verdad se cobra:
    #   · ACTIVA (44): la DEUDA VENCIDA. El capital aqui es el saldo del prestamo
    #     vivo (mediana S/ X) y lo cobrable es la cuota vencida (mediana S/ X):
    #     el 0.72%. Segmentar por capital metia al 94% en el tramo mas alto.
    #   · El resto (castigo): el CAPITAL, como siempre. Ahi el capital SI es lo que
    #     se cobra y los cortes historicos siguen valiendo. (TAREA-034)
    #
    # Se solariza porque los cortes estan en soles y los montos vienen en moneda de
    # origen. `idCartera` se compara numerico: si llegara como texto, un `== 44`
    # fallaria en silencio y toda ACTIVA se segmentaria por capital sin aviso.
    es_activa = pd.to_numeric(df["idCartera"], errors="coerce").eq(44)
    base = np.where(es_activa, df["DeudaVencida"], df["TotalCapital"])
    if "moneda" in df.columns:
        df["MontoSegmentacion"] = solarizar(base, df["moneda"])
    else:
        print("   [Aviso] sin columna `moneda`: la segmentacion no se solariza.")
        df["MontoSegmentacion"] = base
    # Que quede escrito en el CSV de donde salio cada valor: la columna significa
    # cosas distintas segun la cartera y eso no puede quedar implicito.
    df["BaseSegmentacion"] = np.where(es_activa, "DeudaVencida", "TotalCapital")

    # Cortes por cartera. El texto del rango va en la etiqueta a proposito: asi
    # nadie confunde una escala con la otra al ver la pildora en el dashboard.
    CORTES_ACTIVA  = [100, 250, 500, 1000, 2000]     # deuda vencida
    CORTES_CASTIGO = [500, 1000, 3000, 5000, 15000]  # capital (los de siempre)
    # La etiqueta del vacio tambien va por cartera: en castigo se mantiene el texto
    # historico para no cambiarle NADA a las carteras que no son ACTIVA.
    VACIO_ACTIVA, VACIO_CASTIGO = "0.- [Sin Monto]", "0.- [Sin Capital]"

    def _etiquetas(cortes):
        out, previo = [], 0
        for i, c in enumerate(cortes, start=1):
            out.append(f"{i}.- [{previo if previo == 0 else previo + 1} - {c}]")
            previo = c
        out.append(f"{len(cortes) + 1}.- [+{cortes[-1]}]")
        return out

    m = df["MontoSegmentacion"]
    # Sin monto: antes caian al tramo mas alto y encabezaban el orden de prioridad.
    df["RangoCapital"] = VACIO_CASTIGO
    for mascara, cortes, vacio in ((es_activa, CORTES_ACTIVA, VACIO_ACTIVA),
                                   (~es_activa, CORTES_CASTIGO, VACIO_CASTIGO)):
        if not mascara.any():
            continue
        tramos = pd.cut(m[mascara], bins=[-np.inf] + cortes + [np.inf],
                        labels=_etiquetas(cortes))
        df.loc[mascara, "RangoCapital"] = tramos.astype(object).fillna(vacio)

    n_act = int(es_activa.sum())
    n_dol = int(df["moneda"].astype(str).str.strip().str.upper().str.startswith("D").sum()) \
        if "moneda" in df.columns else 0
    print(f"   Segmentacion: {n_act:,} filas de ACTIVA por DeudaVencida | "
          f"{len(df) - n_act:,} por TotalCapital | {n_dol:,} en dolares al TC {TC_USD_SOLES}")

    df = df.sort_values(by=["RangoCapital", "MontoSegmentacion"], ascending=[False, False])
    
    for col in ["MejorCodigo", "UltimoCodigo"]:
        if col in df.columns:
            df[col] = df[col].replace("", pd.NA).fillna(1157)

    return df


def carpeta_del_dia(cartera_id, cfg):
    """Ultima carpeta 'Estrategia DD-MM (<id>-...)' de la cartera, por la fecha del nombre."""
    hoy = date.today()
    mejores = []
    if not os.path.isdir(cfg["dir"]):
        return None
    for root, dirs, _ in os.walk(cfg["dir"]):
        dirs[:] = [sub for sub in dirs if not sub.startswith("_")]
        d = os.path.basename(root)
        m = re.match(r"Estrategia (\d{2})-(\d{2}) \((\d+)-", d)
        if m:
            dirs.clear()  # no descender dentro de las carpetas Estrategia
            if int(m.group(3)) != cartera_id:
                continue
            try:
                f = date(hoy.year, int(m.group(2)), int(m.group(1)))
            except ValueError:
                continue
            if f > hoy:                      # p. ej. carpeta de diciembre vista en enero
                f = date(hoy.year - 1, f.month, f.day)
            mejores.append((f, root))
    if not mejores:
        return None
    return max(mejores)[1]


def con_reintentos(fn, *args, intentos=3, espera=10):
    """Repite la consulta si se corta la conexion con la BD (WinError 10053 / 'Lost connection')."""
    from sqlalchemy.exc import OperationalError, DBAPIError
    for i in range(1, intentos + 1):
        try:
            return fn(*args)
        except (OperationalError, DBAPIError) as e:
            if i == intentos:
                raise
            print(f"   [Aviso] se corto la conexion ({str(e.orig)[:80]}); reintento {i + 1} de {intentos} en {espera}s...",
                  flush=True)
            get_engine().dispose()
            time.sleep(espera)


def paso(nombre, fn, *args):
    t0 = time.time()
    print(f"→ {nombre}...", flush=True)
    r = con_reintentos(fn, *args)
    print(f"   [{time.time() - t0:.1f}s] {len(r):,} filas", flush=True)
    return r


def correr(cartera, salida_arg="", scoring_arg=""):
    """Saca correos.csv de UNA cartera."""
    a = argparse.Namespace(cartera=cartera, salida=salida_arg, scoring=scoring_arg)
    print(f"\n{'=' * 60}\n CARTERA {cartera}\n{'=' * 60}", flush=True)
    t_ini = time.time()

    if a.cartera not in CARTERAS_CORREO:
        print(f"❌ La cartera {a.cartera} no se usa para correos. Solo 19, 44 y 50.")
        sys.exit(1)
    nombre, cfg = next((k, v) for k, v in CARTERAS.items() if str(v.get("id_cartera")) == str(a.cartera))

    if a.salida:
        salida = a.salida
        os.makedirs(salida, exist_ok=True)
    else:
        salida = carpeta_del_dia(a.cartera, cfg)
        if salida is None:
            print(f"❌ No hay ninguna carpeta 'Estrategia DD-MM ({a.cartera}-...)' en {cfg['dir']}. Usa --salida.")
            sys.exit(1)

    df_cam = paso("Campaña activa", get_campanas, (a.cartera,))
    if len(df_cam) != 1:
        print(f"❌ La cartera {a.cartera} tiene {len(df_cam)} campañas activas; se esperaba 1.")
        sys.exit(1)
    campana_id = int(df_cam["idCampana"].iloc[0])
    print(f"   Campaña {campana_id} ({df_cam['Mes'].iloc[0]})")

    df_cli = paso("Clientes y obligaciones", get_clientes, (campana_id,))
    df_obl = paso("Datos de obligacion", get_datos_obligacion, campana_id)
    df_ges = paso("Gestiones", get_gestiones, (campana_id,))
    df_demo = paso("Demograficos", get_demograficos, (campana_id,))
    df_cor = paso("Correos (por lotes)", get_correos, campana_id)
    if df_cor.empty:
        print("⚠️  La campaña no tiene correos activos. No se escribe nada.")
        sys.exit(0)

    # Cruces: mismas llaves que telefonos1.py main() (gestiones y demograficos por Doc_Cartera)
    df = df_cli.merge(df_cor, on="deudor_id", how="inner")
    df = df.merge(df_obl, on="idObligacion", how="left")

    # Orden_Correo: 1 = el correo registrado mas reciente del cliente (mayor idCorreo), 2 = el anterior, etc.
    # Sin ranking de calidad: es solo para mandar primero al 1, luego al 2... (pedido de Analista, 2026-10-05).
    df["Doc_Cartera"] = df["Doc_Cartera"].astype(str).str.strip()
    df["_c"] = df["Correo"].str.lower()
    ult = df.groupby(["Doc_Cartera", "_c"], as_index=False)["idCorreo"].max()
    ult["Orden_Correo"] = ult.groupby("Doc_Cartera")["idCorreo"].rank(ascending=False, method="first").astype(int)
    df = df.merge(ult[["Doc_Cartera", "_c", "Orden_Correo"]], on=["Doc_Cartera", "_c"], how="left").drop(columns=["_c", "idCorreo"])
    df["Doc_Cartera"] = df["Doc_Cartera"].astype(str).str.strip()
    df_ges["Doc_Cartera"] = df_ges["Doc_Cartera"].astype(str).str.strip()
    df = df.merge(df_ges, on="Doc_Cartera", how="left")
    df_demo["Doc_Cartera"] = df_demo["Doc_Cartera"].astype(str).str.strip()
    df = df.merge(df_demo, on="Doc_Cartera", how="left")
    df = df.merge(df_cam[["idCampana", "idCartera", "Cartera", "Mes"]],
                  left_on="campana_id", right_on="idCampana", how="left").drop(columns=["idCampana"])

    # NUEVO (solo 50), con las mismas funciones que telefonos1.py
    if a.cartera == 50:
        df["NUEVO"] = ""
        try:
            ant = get_campana_anterior(campana_id)
            docs = get_documentos_campana(ant) if ant is not None else set()
            if docs:
                df["NUEVO"] = df["Doc_Cartera"].isin(docs).map({True: "NO", False: "SI"})
            else:
                print("   [Aviso] Sin campaña anterior o sin documentos: NUEVO queda vacio.")
        except Exception as e:
            print(f"   [Error] Fallo el calculo de NUEVO: {e}")

    df = columnas_calculadas(df)

    # Cuadrante del motor (ultima corrida). Quien no esta: "Sin cuadrante".
    ruta_sc = a.scoring or os.path.join(cfg["dir"], f"scoring_motor_{nombre}.csv")
    if not os.path.exists(ruta_sc) and not a.scoring:
        for cand in ["telefono_manejo_scoring_tel.csv", "telefono_manejo_scoring.csv"]:
            p = os.path.join(salida, cand)
            if os.path.exists(p):
                ruta_sc = p
                break
    if a.cartera == 44 and not a.scoring:
        # CARTERA_B Activa esta fuera del motor a proposito (rules/20-empresa-datos.md): un scoring_motor viejo engañaria.
        df["Cuadrante_Cobranza"] = "Sin cuadrante"
        print("   CARTERA_B Activa (44) no pasa por el motor: todos 'Sin cuadrante'.")
    elif os.path.exists(ruta_sc):
        dias = (time.time() - os.path.getmtime(ruta_sc)) / 86400
        if dias > 3:
            print(f"   [Aviso] El cuadrante tiene {dias:.0f} dias: corre el motor si necesitas prioridades al dia.")
        sc = pd.read_csv(ruta_sc, dtype={"Doc_Cartera": str}, usecols=["Doc_Cartera", "Cuadrante_Cobranza"],
                         encoding="utf-8-sig")
        sc["Doc_Cartera"] = sc["Doc_Cartera"].str.strip()
        mapa = sc.drop_duplicates("Doc_Cartera").set_index("Doc_Cartera")["Cuadrante_Cobranza"]
        df["Cuadrante_Cobranza"] = df["Doc_Cartera"].map(mapa).fillna("Sin cuadrante")
        print(f"   Cuadrante: {ruta_sc} (modificado {time.strftime('%d-%m %H:%M', time.localtime(os.path.getmtime(ruta_sc)))})")
    else:
        df["Cuadrante_Cobranza"] = "Sin cuadrante"
        print(f"   [Aviso] No hay {ruta_sc}: todos quedan 'Sin cuadrante'.")

    # Orden: el de telefono_manejo.csv (copia de cols_orden de telefonos1.py) sin lo de telefono, + Correo y Cuadrante
    # Copia textual de telefonos1.py: cols_orden (2026-10-05)
    cols_orden = [
        "idObligacion", "Doc_Cartera","Operador_id","producto","moneda","nrooperacion","operacion","NombreDeudor","Nombre",
        "Cartera", "Mes", "desc_campania", "monto_campania",
        "TotalCapital", "TotalDeuda", "DeudaVencida", "MontoSegmentacion", "BaseSegmentacion", "RangoCapital", "Sueldo",
        "Numero", "Contacto", "tipoCtobusqueda", "idTelefono",
        "MejorEstadoContacto", "MejorCodigoGestion", "MejorResultadoGestion",
        "NroGest_CallTel", "plan_regulador", "fecha_vencimiento", "anio_castigo",
        "MejorCodigo", "UltimoCodigo", "FechaUltimaGestion", "NroGestiones","Tipo_InicioGestion","IdSegmento",
        "FechaCompra",
        "campana_id","idCartera","cosecha",
        # --- NUEVAS VARIABLES PREDICTIVAS ---
        "cargo_trab", "info_patrimonial", "sexo", "Edad",
        "PLAZO", "ORIGEN", "solicitud_credito", "anio_enriquecimiento", "inbound", "prioridad", "dias_mora",
        "NUEVO"
    ]

    cols = [c for c in cols_orden if c in df.columns] + ["Correo", "Orden_Correo", "Cuadrante_Cobranza"]
    df = df[cols]

    ruta = os.path.join(salida, "correos.csv")
    df.to_csv(ruta, index=False, encoding="utf-8-sig")
    print(f"\n✅ correos.csv: {ruta}")
    print(f"   {len(df):,} filas | {df['Doc_Cartera'].nunique():,} clientes | "
          f"{df['Correo'].str.lower().nunique():,} correos unicos | "
          f"{os.path.getsize(ruta) / 1048576:.2f} MB | {time.time() - t_ini:.0f}s en total")


def main():
    ap = argparse.ArgumentParser(description="Correos de la campaña activa (19, 44 o 50) -> correos.csv")
    ap.add_argument("carteras", nargs="?", default=CARTERAS_GLOBALES,
                    help='una o varias separadas por coma, p. ej. "50" o "19,50"; por defecto CARTERAS_GLOBALES')
    ap.add_argument("--salida", default="", help="carpeta donde dejar correos.csv (solo con UNA cartera)")
    ap.add_argument("--scoring", default="", help="scoring_motor_<CARTERA>.csv (solo con UNA cartera)")
    a = ap.parse_args()
    try:
        carteras = [int(x) for x in str(a.carteras).replace(" ", "").split(",") if x]
    except ValueError:
        print(f'❌ CARTERAS_GLOBALES = "{a.carteras}" no es valido. Ejemplos: "50" o "19,50,44".')
        sys.exit(1)
    malas = [c for c in carteras if c not in CARTERAS_CORREO]
    if not carteras or malas:
        print(f"❌ Carteras no validas para correos: {malas or carteras}. Solo 19, 44 y 50.")
        sys.exit(1)
    if (a.salida or a.scoring) and len(carteras) > 1:
        print("❌ --salida y --scoring solo se usan con una cartera.")
        sys.exit(1)

    resumen = {}
    for c in carteras:
        try:
            correr(c, a.salida, a.scoring)
            resumen[c] = "OK"
        except SystemExit as e:          # el problema de una cartera no detiene a las demas
            resumen[c] = "no se genero" if e.code else "sin correos"
        except Exception as e:
            print(f"❌ Cartera {c}: {type(e).__name__}: {str(e)[:200]}")
            resumen[c] = "ERROR (ver arriba)"
    print("\nResumen: " + " | ".join(f"{c}: {r}" for c, r in resumen.items()))


if __name__ == "__main__":
    main()
