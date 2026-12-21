#!/usr/bin/env python
"""Genera informes de KPIs de cierre (HTML y Excel) por grupo de ejecutivos.

Dos grupos: "formacion" (ejecutivos nuevos) y "fabricacion" (desde el inicio del mes).
Cada grupo produce informe_<grupo>.html e informe_<grupo>.xlsx con tres tablas:
  1. Fecha > ejecutivo > origen de la gestión (Cartera_G: sin origen)
  2. Entidad > rango de capital (en Cartera_C: cosecha > rango de capital)
  3. Ejecutivo > rango de capital

Al ejecutarlo pregunta la cartera (COD_AX-CARTERA_A, CARTERA_B Castigo, Cartera_O, Cartera_C o Cartera_G) y el rango de
fechas. La campaña activa de la cartera se busca sola en la BD. Cartera_G se lee de su propia BD
(bd_cartera_g) con el mismo .env que los demás scripts (variables *_CARTERA_G, ver conectar()).
En Crm_Sistema las fechas deben caer dentro de la campaña activa (fecha de inicio y fin de la campaña) y la
cartera debe tener una sola campaña activa; si no, el script se detiene (Analista, 2026-10-31).
También se usa desde la página local app_informe_kpis.py (Lanzar_Informe_KPIs.bat): se elige cartera y fechas,
«Actualizar» muestra el informe y «Exportar» guarda el HTML y el Excel en `salida`.

Dependencias: pandas, openpyxl y pymysql.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# --------------------------------------------------------------------------- #
# CONFIGURACIÓN: edita aquí y ejecuta el script sin parámetros.
# (Los parámetros de línea de comandos, si se pasan, tienen prioridad.)
# --------------------------------------------------------------------------- #
SALIDA = "salida"                                    # carpeta de salida (relativa a este script, o absoluta)
DESDE = None                                         # YYYY-MM-DD; None = se pregunta al ejecutar (ENTER = día 1 del mes)
HASTA = None                                         # YYYY-MM-DD; None = se pregunta al ejecutar (ENTER = hoy)

# Base de datos (MySQL, solo lectura): MISMO .env que los demás scripts (db_config.py).
#   bd_crm : DB_HOST, DB_PORT, DB_USER, DB_PASSWORD y DB_NAME (por defecto bd_crm)
#   Cartera_G     : DB_NAME_CARTERA_G (por defecto bd_cartera_g). DB_HOST_CARTERA_G, DB_USER_CARTERA_G,
#                DB_PASSWORD_CARTERA_G y DB_PORT_CARTERA_G son opcionales: si no están, usa las generales.
# Una variable de entorno con el mismo nombre tiene prioridad sobre el .env.
# ENV_ARCHIVO es relativo a este script; si el .env está en otra carpeta, pon la ruta completa.
ENV_ARCHIVO = ".env"

# Carteras del menú. La campaña ACTIVA se busca sola en la BD:
#   crm_sistema: todas las campañas activas de cartera_id (activo = 1, eliminado = 0).
#   cartera_g : las campañas activas de su BD; si hay varias, pregunta cuál. Si no encuentra
#            ninguna, usa CARTERA_G_CAMPANA_ID del .env (la misma que usa Cartera_G_telefonos_2.py).
# grupos: "config"  = FORMACION y FABRICACION de abajo (lista fija de IDs).
#         "campana" = un solo informe "Fabricación" con TODOS los ejecutivos asignados a la
#                     campaña activa de esa cartera (campana_gestor). Los de otras carteras
#                     que hicieron alguna gestión suelta aquí NO aparecen.
# entidad: "cosecha" = la primera tabla muestra cada cosecha tal cual (Cartera_C: COS1, COS2, COS4...).
#          Sin esta clave, las cosechas se agrupan por los prefijos de Cartera_A (ENT_PREFIJOS) y el
#          resto va a "Otros".
CARTERAS = {
    "57":     {"nombre": "COD_AX-CARTERA_A",  "bd": "crm_sistema", "cartera_id": 57, "grupos": "config"},
    "50":     {"nombre": "CARTERA_B Castigo", "bd": "crm_sistema", "cartera_id": 50, "grupos": "campana"},
    "39":     {"nombre": "Cartera_O",  "bd": "crm_sistema", "cartera_id": 39, "grupos": "campana"},
    "19":     {"nombre": "Cartera_C",  "bd": "crm_sistema", "cartera_id": 19, "grupos": "campana",
               "entidad": "cosecha"},
    "CARTERA_G": {"nombre": "Cartera_G",      "bd": "cartera_g",  "cartera_id": None, "grupos": "campana"},
}

# Cartera_G: SOLO estos gestores (Gestor_id). Se puede cambiar en el .env con CARTERA_G_GESTOR_IDS=28,195
# (la misma variable que usa Cartera_G_telefonos_2.py). Vacío = todos los de la campaña.
CARTERA_G_GESTORES_DEFECTO = "28,195"

# Filtros de las consultas
TIPOS_GESTION = (1, 3, 8, 10, 13, 14, 15)            # canales de gestión incluidos
TIPO_CAMBIO_USD = 3.5                                # conversión de capital en dólares (moneda 'D') a soles

# Por grupo: nombre del informe y agentes {ID: nombre}. Un grupo con agentes vacío no se genera.
# El orden de los IDs es el orden de las filas. Con nombre "" se usa el de la tabla de agentes (BD).
FORMACION = {
    "nombre": "Etapa de formación",
    "agentes": {
        310: "Asesor_01",
        313: "Asesor_02",
        314: "Asesor_03",
        315: "Asesor_04",
        318: "Asesor_05",
        319: "Asesor_06",
    },
}
FABRICACION = {
    "nombre": "Fabricación",
    "agentes": {
        115: "Asesor_07",
        300: "Asesor_08",
        272: "Asesor_09",
        143: "Asesor_10",
        290: "Asesor_11",
        7: "Asesor_12",
    },
}

# Semáforo: escala de color en estas columnas, calculada en cada tabla.
#   Rojo = 0 · ámbar = la mitad del máximo · verde = el valor más alto de la columna (tonos intermedios entre ellos).
#   Las filas principales se comparan entre sí y las subfilas entre sí (todas las de la tabla).
#   La fila Total no se colorea. Para quitar una columna, bórrala de la lista.
SEMAFORO = ["contactados", "contactabilidad", "recaudo"]

# --------------------------------------------------------------------------- #
# Constantes
# --------------------------------------------------------------------------- #
GRUPOS_DEFECTO = {
    "formacion": "Etapa de formación",
    "fabricacion": "Fabricación",
}

ENT_PREFIJOS = [("CARTERA_E", "CARTERA_E"), ("COD_DQ", "COD_DQP"), ("COD_IB", "COD_IB"), ("COD_FP", "COD_FP"), ("CARTERA_G", "CARTERA_G")]
ENT_ORDEN = ["CARTERA_E", "COD_DQP", "COD_IB", "COD_FP", "CARTERA_G", "Otros"]

RANGOS = {
    "1": "R1 · hasta S/ 500",
    "2": "R2 · 501–1,000",
    "3": "R3 · 1,001–3,000",
    "4": "R4 · 3,001–5,000",
    "5": "R5 · 5,001–15,000",
    "6": "R6 · más de 15,000",
}
SIN_RANGO = "Sin rango"
SIN_COSECHA = "Sin cosecha"
RANGO_ORDEN = list(RANGOS.values()) + [SIN_RANGO]

CONTACTADO = "Contacto Directo"

# Origen de la gestión (gestion.origenCrm_Sistema_id, ANALISIS-030): módulo de Crm_Sistema desde el que se registró.
# El catálogo de la BD (origen_crm_sistema) solo trae 1 a 6 (y dice «Macador»); el 0 y el 7 existen en gestion.
ORIGENES = {3: "Marcador", 2: "Estrategia", 1: "Segmentación", 4: "Alarmas", 6: "Búsqueda", 5: "Inbounds",
            7: "Negociación", 0: "Sin origen"}

# (clave, encabezado, tipo de formato)
KPI_COLUMNAS = [
    ("gestiones", "Gestiones", "int"),
    ("clientes", "Clientes gestionados", "int"),
    ("contactados", "Contactados", "int"),
    ("contactabilidad", "Contactabilidad", "pct0"),
    ("intensidad", "Intensidad", "dec2"),
    ("conversion", "Conversión", "pct1"),
    ("promesas", "Promesas (clientes)", "int"),
    ("monto", "Monto prometido", "money"),
    ("cierre", "Cierre", "pct1"),
    ("pagos", "Pagos (clientes)", "int"),
    ("recaudo", "Recaudo", "money"),
    ("ticket", "Ticket", "money"),
]

EXCEL_FORMATOS = {
    "int": "#,##0",
    "pct0": "0%",
    "pct1": "0.0%",
    "dec2": "0.00",
    "money": '"S/ "#,##0',
}

# Colores del semáforo (paleta de la casa), hex sin "#"
SEM_ROJO, SEM_AMBAR, SEM_VERDE = "C0473B", "E0892B", "2E7D32"
SEM_TEXTO_CLARO, SEM_TEXTO_OSCURO = "FFFFFF", "1F2933"

NOMBRES_TABLAS = [
    ("t1", "Entidad y rango", "Entidad / Rango de capital"),
    ("t2", "Fecha y ejecutivo", "Fecha / Ejecutivo"),
    ("t3", "Ejecutivo y rango", "Ejecutivo / Rango de capital"),
]


# --------------------------------------------------------------------------- #
# Carga y preparación
# --------------------------------------------------------------------------- #
def entidad_de(cosecha) -> str:
    c = str(cosecha).strip().upper() if pd.notna(cosecha) else ""
    for prefijo, nombre in ENT_PREFIJOS:
        if c.startswith(prefijo):
            return nombre
    return "Otros"


def cosecha_tal_cual(cosecha) -> str:
    """Carteras con entidad "cosecha" (Cartera_C): la cosecha como está en la BD; vacía -> Sin cosecha."""
    c = str(cosecha).strip() if pd.notna(cosecha) else ""
    return c or SIN_COSECHA


def rango_de(capital) -> str:
    """Rango según capital (misma regla que la fórmula de Excel): vacío -> Sin rango."""
    if pd.isna(capital):
        return SIN_RANGO
    for tope, clave in ((500, "1"), (1000, "2"), (3000, "3"), (5000, "4"), (15000, "5")):
        if capital <= tope:
            return RANGOS[clave]
    return RANGOS["6"]


def _marcas(valores) -> str:
    return ",".join(["%s"] * len(valores))


def consultas(desde: str, hasta_excl: str, ctx: dict) -> dict:
    """Devuelve {nombre: (sql, params)}.

    `hasta_excl` es el día SIGUIENTE al último pedido: las fechas se filtran con
    `>= desde AND < hasta_excl`, así se incluye el último día completo aunque la
    columna sea DATETIME (con `<= hasta` se perdía todo lo posterior a las 00:00).
    """
    camp, tipos, cart = _marcas(ctx["campanas"]), _marcas(TIPOS_GESTION), _marcas(ctx["cartera_ids"])
    CAMPANAS, CARTERAS_ID = tuple(ctx["campanas"]), tuple(ctx["cartera_ids"])
    if ctx["bd"] == "cartera_g":
        return consultas_cartera_g(desde, hasta_excl, CAMPANAS, CARTERAS_ID, camp, tipos, cart)
    # Clientes NO va aquí: se pide después, solo para los deudores con actividad en el periodo
    # (clientes_con_actividad). Antes traía la campaña completa: en Cartera_C cientos de miles de deudores.
    return {
        # STRAIGHT_JOIN: arranca por gestion (índice de fecha). Sin él MySQL entraba por tipogestion
        # y recorría millones de gestiones: ~57 s en todas las carteras (ANALISIS-029).
        "Gestiones": (
            f"""
            SELECT STRAIGHT_JOIN gestion.Deudor_id, gestion.Gestor_id AS Agente_id, gestion.fecha_gestion,
                   contactabilidad.descripcion AS estado_contabilidad, gestion.origenCrm_Sistema_id AS origen
            FROM gestion
            INNER JOIN campana ON campana.idCampana = gestion.Campana_id
            INNER JOIN cartera ON cartera.idCartera = campana.Cartera_id
            INNER JOIN tipogestion ON tipogestion.idtipogestion = gestion.tipogestion_id
            INNER JOIN resultado ON resultado.idResultado = gestion.Resultado_id
            INNER JOIN contactabilidad ON contactabilidad.idContactabilidad = resultado.Contactabilidad_id
            WHERE gestion.eliminado = 0
              AND gestion.fecha_gestion >= %s AND gestion.fecha_gestion < %s
              AND gestion.cartera_id IN ({cart}) AND gestion.tipogestion_id IN ({tipos})
            """,
            (desde, hasta_excl, *CARTERAS_ID, *TIPOS_GESTION),
        ),
        # Arranca por las gestiones del periodo y entra a compromiso por Gestion_id (compromiso no
        # tiene índice por campaña). Mismos JOIN y filtros que antes (ANALISIS-029).
        "Compromisos": (
            f"""
            SELECT STRAIGHT_JOIN compromiso.Deudor_id, compromiso.Gestor_id AS Agente_id, compromiso.monto,
                   gestion.fecha_gestion, gestion.origenCrm_Sistema_id AS origen
            FROM gestion
            INNER JOIN compromiso ON compromiso.Gestion_id = gestion.idGestion
            INNER JOIN campana ON campana.idCampana = compromiso.Campana_id
            INNER JOIN cartera ON cartera.idCartera = campana.Cartera_id
            WHERE campana.cartera_id IN ({cart}) AND compromiso.eliminado = 0
              AND gestion.fecha_gestion >= %s AND gestion.fecha_gestion < %s
            """,
            (*CARTERAS_ID, desde, hasta_excl),
        ),
        "Pagos": (
            f"""
            SELECT pago.Deudor_id, pago.Gestor_id AS Agente_id, pago.fecha_pago,
                   pago.importe_mn AS importe
            FROM pago
            INNER JOIN campana ON campana.idCampana = pago.Campana_id
            INNER JOIN cartera ON cartera.idCartera = campana.Cartera_id
            WHERE pago.eliminado = 0
              AND pago.fecha_pago >= %s AND pago.fecha_pago < %s
              AND cartera.idcartera IN ({cart})
            """,
            (desde, hasta_excl, *CARTERAS_ID),
        ),
        "Agentes": (
            f"""
            SELECT persona.idPersona AS idAgente, MAX(persona.PrimNomyApePat) AS nombre_apellido
            FROM campana_gestor
            INNER JOIN persona ON persona.idPersona = campana_gestor.Persona_id
            WHERE campana_gestor.campana_id IN ({camp})
            GROUP BY persona.idPersona
            """,
            CAMPANAS,
        ),
    }


def clientes_con_actividad(conn, hojas: dict, ctx: dict, lote: int = 1000) -> pd.DataFrame:
    """Capital y cosecha SOLO de los deudores con gestiones, promesas o pagos en el periodo (ANALISIS-029).

    Mismos JOIN y filtros que la consulta Clientes anterior, más `Deudor_id IN (...)`. Se suman TODAS
    las obligaciones del deudor en las campañas activas, así entidad y rango no cambian; los demás
    deudores de la campaña nunca se usaban (el cruce de cargar_datos() es por Deudor_id).
    Se consulta por lotes de `lote` deudores.
    """
    ids = set()
    for n in ("Gestiones", "Compromisos", "Pagos"):
        ids.update(int(i) for i in pd.to_numeric(hojas[n]["Deudor_id"], errors="coerce").dropna())
    ids = sorted(ids)
    camp = _marcas(ctx["campanas"])
    partes = []
    for i in range(0, len(ids), lote):
        bloque = ids[i:i + lote]
        sql = f"""
            SELECT STRAIGHT_JOIN obligacion.Deudor_id,
                   MIN(obligacion.cosecha) AS cosecha,
                   SUM(CASE WHEN obligacion.moneda = 'D' THEN obligacion.capital * %s
                            ELSE obligacion.capital END) AS capital
            FROM obligacion
            INNER JOIN campana ON campana.idCampana = obligacion.Campana_id
            INNER JOIN deudor ON deudor.idDeudor = obligacion.Deudor_id
            WHERE obligacion.eliminado = 0 AND obligacion.campana_id IN ({camp})
              AND obligacion.Deudor_id IN ({_marcas(bloque)})
            GROUP BY obligacion.Deudor_id
            """
        partes.append(consultar(conn, sql, (TIPO_CAMBIO_USD, *ctx["campanas"], *bloque)))
    partes = [p for p in partes if not p.empty]
    if not partes:
        return pd.DataFrame(columns=["Deudor_id", "cosecha", "capital"])
    return pd.concat(partes, ignore_index=True)


def consultas_cartera_g(desde, hasta_excl, CAMPANAS, CARTERAS_ID, camp, tipos, cart) -> dict:
    """Mismas tablas para la BD de Cartera_G (bd_cartera_g), con las columnas que usa
    Cartera_G_telefonos_2.py: el pago se convierte a soles con moneda/monto/tipo_cambio,
    y la entidad es siempre CARTERA_G (la tabla 1 sale como CARTERA_G › rango de capital).
    Los agentes de la campaña se buscan aparte (agentes_cartera_g)."""
    return {
        "Clientes": (
            f"""
            SELECT obligacion.Deudor_id,
                   'CARTERA_G' AS cosecha,
                   SUM(CASE WHEN obligacion.moneda = 'D' THEN obligacion.capital * %s
                            ELSE obligacion.capital END) AS capital
            FROM obligacion
            WHERE obligacion.eliminado = 0 AND obligacion.campana_id IN ({camp})
            GROUP BY obligacion.Deudor_id
            """,
            (TIPO_CAMBIO_USD, *CAMPANAS),
        ),
        "Gestiones": (
            f"""
            SELECT gestion.Deudor_id, gestion.Gestor_id AS Agente_id, gestion.fecha_gestion,
                   contactabilidad.descripcion AS estado_contabilidad
            FROM gestion
            INNER JOIN campana ON campana.idCampana = gestion.Campana_id
            INNER JOIN resultado ON resultado.idResultado = gestion.Resultado_id
            INNER JOIN contactabilidad ON contactabilidad.idContactabilidad = resultado.Contactabilidad_id
            WHERE gestion.eliminado = 0
              AND gestion.fecha_gestion >= %s AND gestion.fecha_gestion < %s
              AND campana.Cartera_id IN ({cart}) AND gestion.tipogestion_id IN ({tipos})
            """,
            (desde, hasta_excl, *CARTERAS_ID, *TIPOS_GESTION),
        ),
        "Compromisos": (
            f"""
            SELECT compromiso.Deudor_id, compromiso.Gestor_id AS Agente_id,
                   CASE WHEN compromiso.moneda = 'D' THEN compromiso.monto * %s
                        ELSE compromiso.monto END AS monto,
                   gestion.fecha_gestion
            FROM compromiso
            INNER JOIN campana ON campana.idCampana = compromiso.Campana_id
            INNER JOIN gestion ON gestion.idGestion = compromiso.Gestion_id
            WHERE campana.Cartera_id IN ({cart}) AND compromiso.eliminado = 0
              AND gestion.fecha_gestion >= %s AND gestion.fecha_gestion < %s
            """,
            (TIPO_CAMBIO_USD, *CARTERAS_ID, desde, hasta_excl),
        ),
        "Pagos": (
            f"""
            SELECT pago.Deudor_id, pago.Gestor_id AS Agente_id, pago.fecha_pago,
                   IF(pago.moneda = 'S', pago.monto,
                      IF(pago.moneda = 'D', pago.monto * COALESCE(pago.tipo_cambio, %s), 0)) AS importe
            FROM pago
            INNER JOIN campana ON campana.idCampana = pago.Campana_id
            WHERE pago.eliminado = 0
              AND pago.fecha_pago >= %s AND pago.fecha_pago < %s
              AND campana.Cartera_id IN ({cart})
            """,
            (TIPO_CAMBIO_USD, desde, hasta_excl, *CARTERAS_ID),
        ),
    }


def leer_env(ruta: Path) -> dict:
    """Lee un archivo .env simple (CLAVE=valor, # comentarios, comillas opcionales)."""
    valores = {}
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
            linea = linea.strip()
            if not linea or linea.startswith("#") or "=" not in linea:
                continue
            clave, _, valor = linea.partition("=")
            valores[clave.strip()] = valor.strip().strip("'\"")
    return valores


def conectar(bd: str):
    """Conecta a bd_crm (bd="crm_sistema") o a la BD de Cartera_G (bd="cartera_g").

    Misma lógica que db_config.py: para Cartera_G busca primero DB_USER_CARTERA_G, DB_HOST_CARTERA_G, etc.
    y, si no están, usa las generales. El nombre de la BD sale de DB_NAME / DB_NAME_CARTERA_G.
    """
    try:
        import pymysql
    except ImportError:
        sys.exit("ERROR: falta el paquete pymysql (pip install pymysql).")

    ruta_env = ruta_script(ENV_ARCHIVO)
    env = leer_env(ruta_env)
    if not env:
        print(f"  Aviso: no se encontró {ruta_env}; se usarán solo las variables de entorno.")

    def leer(nombre):
        return os.environ.get(nombre) or env.get(nombre, "")

    def var(nombre):
        if bd == "cartera_g":
            return leer(f"{nombre}_CARTERA_G") or leer(nombre)
        return leer(nombre)

    cfg = {k: var(k) for k in ("DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD")}
    base = (leer("DB_NAME_CARTERA_G") or "bd_cartera_g") if bd == "cartera_g" else (leer("DB_NAME") or "bd_crm")
    faltan = [k for k in ("DB_HOST", "DB_USER", "DB_PASSWORD") if not cfg[k]]
    if faltan:
        sys.exit(f"ERROR: faltan {', '.join(faltan)} en {ruta_env} (o como variables de entorno).")
    try:
        puerto = int(cfg["DB_PORT"] or 3306)
    except ValueError:
        sys.exit(f"ERROR: DB_PORT no es un número: {cfg['DB_PORT']!r}")
    try:
        conn = pymysql.connect(host=cfg["DB_HOST"], port=puerto, user=cfg["DB_USER"], password=cfg["DB_PASSWORD"],
                               database=base, charset="utf8mb4", connect_timeout=15)
    except pymysql.MySQLError as e:
        sys.exit(f"ERROR: no se pudo conectar a la base de datos {base}: {e}")
    return conn, base, env


def consultar(conn, sql: str, params: tuple) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        columnas = [c[0] for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=columnas)


def cargar_datos(conn, desde: pd.Timestamp, hasta: pd.Timestamp, ctx: dict) -> dict:
    """Consulta la base de datos y devuelve DataFrames normalizados.

    G, K y P quedan con columnas: Deudor_id, agente, fecha, entidad, rango (+ estado / monto / importe).
    """
    hasta_excl = (hasta + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    hojas = {n: consultar(conn, sql, p)
             for n, (sql, p) in consultas(desde.strftime("%Y-%m-%d"), hasta_excl, ctx).items()}
    if "Clientes" not in hojas:   # crm_sistema: solo los deudores con actividad en el periodo (ANALISIS-029)
        hojas["Clientes"] = clientes_con_actividad(conn, hojas, ctx)
    for n, df in hojas.items():
        print(f"  {n:<12}{len(df):>9,} filas")

    clientes = hojas["Clientes"].copy()
    clientes["Deudor_id"] = pd.to_numeric(clientes["Deudor_id"], errors="coerce")
    clientes = clientes.dropna(subset=["Deudor_id"]).drop_duplicates("Deudor_id")
    clientes["Deudor_id"] = clientes["Deudor_id"].astype("int64")
    por_cosecha = ctx.get("entidad") == "cosecha"   # Cartera_C: cada cosecha tal cual
    clientes["entidad"] = clientes["cosecha"].map(cosecha_tal_cual if por_cosecha else entidad_de)
    clientes["rango"] = pd.to_numeric(clientes["capital"], errors="coerce").map(rango_de)
    clientes = clientes[["Deudor_id", "entidad", "rango"]]

    def preparar(df, col_fecha, extra):
        df = df[["Deudor_id", "Agente_id", col_fecha] + extra].copy()
        df = df.rename(columns={"Agente_id": "agente", col_fecha: "fecha"})
        df["Deudor_id"] = pd.to_numeric(df["Deudor_id"], errors="coerce")
        df["agente"] = pd.to_numeric(df["agente"], errors="coerce")
        df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce").dt.normalize()
        df = df.dropna(subset=["Deudor_id", "agente", "fecha"])
        df[["Deudor_id", "agente"]] = df[["Deudor_id", "agente"]].astype("int64")
        df = df.merge(clientes, on="Deudor_id", how="left")
        df["entidad"] = df["entidad"].fillna("Otros")
        df["rango"] = df["rango"].fillna(SIN_RANGO)
        return df

    con_origen = "origen" in hojas["Gestiones"].columns   # Crm_Sistema: origen de la gestión (ANALISIS-030); Cartera_G no
    extra_origen = ["origen"] if con_origen else []
    G = preparar(hojas["Gestiones"], "fecha_gestion", ["estado_contabilidad"] + extra_origen)
    G["estado_contabilidad"] = G["estado_contabilidad"].astype(str).str.strip()
    K = preparar(hojas["Compromisos"], "fecha_gestion", ["monto"] + extra_origen)
    K["monto"] = pd.to_numeric(K["monto"], errors="coerce").fillna(0.0)
    P = preparar(hojas["Pagos"], "fecha_pago", ["importe"])
    P["importe"] = pd.to_numeric(P["importe"], errors="coerce").fillna(0.0)
    if con_origen:   # los pagos no están ligados a una gestión: no tienen origen
        P["origen"] = float("nan")

    if "Agentes" not in hojas:   # Cartera_G: ejecutivos asignados a la campaña
        hojas["Agentes"] = agentes_cartera_g(conn, ctx["campanas"], ctx.get("gestores"))
        print(f"  {'Agentes':<12}{len(hojas['Agentes']):>9,} filas")
    Agente_Ejecutor = hojas["Agentes"].copy()
    Agente_Ejecutor["idAgente"] = pd.to_numeric(Agente_Ejecutor["idAgente"], errors="coerce")
    Agente_Ejecutor = Agente_Ejecutor.dropna(subset=["idAgente"])
    nombres = {int(i): str(n).strip() for i, n in zip(Agente_Ejecutor["idAgente"], Agente_Ejecutor["nombre_apellido"])}

    # Los de la campaña (campana_gestor) son los ejecutivos "de esta cartera en esta campaña".
    return {"G": G, "K": K, "P": P, "nombres": nombres, "agentes_campana": list(nombres),
            "por_cosecha": por_cosecha, "con_origen": con_origen}


def agentes_cartera_g(conn, campanas, gestores=None) -> pd.DataFrame:
    """Ejecutivos de Cartera_G que entran al informe.

    Con `gestores` (CARTERA_G_GESTOR_IDS, por defecto 28 y 195): SOLO esos, en ese orden.
    Sin `gestores`: los asignados a la campaña (campana_gestor + persona) y, si esa BD no
    tuviera campana_gestor, los gestores de las obligaciones de la campaña."""
    nombre = "MAX(CONCAT_WS(' ', persona.primer_nombre, persona.apellido_paterno)) AS nombre_apellido"
    if gestores:
        df = consultar(conn, f"""
            SELECT persona.idPersona AS idAgente, {nombre}
            FROM persona
            WHERE persona.idPersona IN ({_marcas(gestores)})
            GROUP BY persona.idPersona
        """, tuple(gestores))
        # Mismo orden que en la configuración; si alguno no está en persona, igual entra.
        nombres = dict(zip(pd.to_numeric(df["idAgente"]).astype(int), df["nombre_apellido"]))
        return pd.DataFrame({"idAgente": list(gestores),
                             "nombre_apellido": [nombres.get(g) or f"Agente {g}" for g in gestores]})
    camp = _marcas(campanas)
    try:
        return consultar(conn, f"""
            SELECT persona.idPersona AS idAgente, {nombre}
            FROM campana_gestor
            INNER JOIN persona ON persona.idPersona = campana_gestor.Persona_id
            WHERE campana_gestor.campana_id IN ({camp})
            GROUP BY persona.idPersona
        """, tuple(campanas))
    except Exception as e:  # tabla/columna inexistente en esta BD
        print(f"  Aviso: no se pudo leer campana_gestor en Cartera_G ({e}); "
              "se usan los gestores asignados a las obligaciones de la campaña.")
        return consultar(conn, f"""
            SELECT persona.idPersona AS idAgente, {nombre}
            FROM obligacion
            INNER JOIN persona ON persona.idPersona = obligacion.Gestor_id
            WHERE obligacion.eliminado = 0 AND obligacion.campana_id IN ({camp})
            GROUP BY persona.idPersona
        """, tuple(campanas))


# --------------------------------------------------------------------------- #
# Cartera, campaña activa y fechas (interactivo)
# --------------------------------------------------------------------------- #
def _input(texto: str) -> str:
    try:
        return input(texto).strip()
    except EOFError:   # sin consola: se toma el valor por defecto
        return ""


def elegir_cartera() -> str:
    claves = list(CARTERAS)
    print("\nCarteras disponibles:")
    for i, c in enumerate(claves, 1):
        extra = "  [BD Cartera_G]" if CARTERAS[c]["bd"] == "cartera_g" else f"  [Crm_Sistema {CARTERAS[c]['cartera_id']}]"
        print(f"  {i}) {CARTERAS[c]['nombre']}{extra}")
    while True:
        txt = _input("¿Qué cartera quieres? (número, ENTER = cancelar): ")
        if not txt:
            sys.exit("Cancelado.")
        if txt.isdigit() and 1 <= int(txt) <= len(claves):
            return claves[int(txt) - 1]
        print(f"  Elige un número entre 1 y {len(claves)}.")


def clave_cartera(texto: str) -> str:
    """Acepta la clave (57, CARTERA_G) o el nombre (cod_ax-cartera_a, cartera_b castigo...) de --cartera."""
    t = texto.strip().upper()
    for clave, cfg in CARTERAS.items():
        if t in (clave.upper(), cfg["nombre"].upper(), cfg["nombre"].upper().replace(" ", "-")):
            return clave
    sys.exit(f"ERROR: cartera no reconocida: {texto!r}. Opciones: {', '.join(CARTERAS)}")


def leer_fecha(texto: str):
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y"):
        try:
            return pd.Timestamp(datetime.strptime(texto.strip(), fmt))
        except ValueError:
            pass
    return None


def pedir_fechas(hoy: pd.Timestamp):
    """Pregunta el rango (DD/MM/AAAA). ENTER = día 1 del mes actual / hoy."""
    def pedir(etq, defecto):
        while True:
            txt = _input(f"{etq} (DD/MM/AAAA) [ENTER = {fecha_txt(defecto)}]: ")
            if not txt:
                return defecto
            f = leer_fecha(txt)
            if f is not None:
                return f
            print("  Formato no válido. Ejemplo: 01/10/2026")

    print()
    while True:
        desde = pedir("Desde", hoy.replace(day=1))
        hasta = pedir("Hasta", hoy)
        if desde <= hasta:
            return desde, hasta
        print("  La fecha 'Desde' es posterior a 'Hasta'. Vuelve a ingresarlas.")


def campanas_activas(conn, cartera_id=None) -> pd.DataFrame:
    filtro = "AND ca.Cartera_id = %s" if cartera_id is not None else ""
    sql = f"""
        SELECT ca.idCampana, ca.Cartera_id AS idCartera, c.nombre AS Cartera, ca.nombre AS Campana
        FROM campana ca
        INNER JOIN cartera c ON c.idCartera = ca.Cartera_id
        WHERE ca.activo = 1 AND ca.eliminado = 0 {filtro}
        ORDER BY ca.idCampana
    """
    return consultar(conn, sql, (cartera_id,) if cartera_id is not None else ())


def campanas_de_cartera(conn, cartera_id: int, limite: int = 12) -> pd.DataFrame:
    """Últimas campañas de la cartera en Crm_Sistema (activas y pasadas, no eliminadas), de la más reciente a la más
    antigua. Las usa la página para elegir una campaña pasada (Analista, 2026-11-02)."""
    sql = """
        SELECT ca.idCampana, ca.Cartera_id AS idCartera, c.nombre AS Cartera, ca.nombre AS Campana,
               ca.fecha_inicio, ca.fecha_fin, ca.activo
        FROM campana ca
        INNER JOIN cartera c ON c.idCartera = ca.Cartera_id
        WHERE ca.Cartera_id = %s AND ca.eliminado = 0
        ORDER BY ca.fecha_inicio DESC, ca.idCampana DESC
        LIMIT %s
    """
    return consultar(conn, sql, (cartera_id, int(limite)))


def campana_elegida(conn, cartera_id: int, id_campana: int) -> pd.DataFrame:
    """La campaña pedida, solo si es de esa cartera y no está eliminada (activa o pasada)."""
    sql = """
        SELECT ca.idCampana, ca.Cartera_id AS idCartera, c.nombre AS Cartera, ca.nombre AS Campana
        FROM campana ca
        INNER JOIN cartera c ON c.idCartera = ca.Cartera_id
        WHERE ca.idCampana = %s AND ca.Cartera_id = %s AND ca.eliminado = 0
    """
    df = consultar(conn, sql, (int(id_campana), cartera_id))
    if not df.empty:
        df = df[pd.to_numeric(df["idCampana"], errors="coerce") == int(id_campana)]
    return df[["idCampana", "idCartera", "Cartera", "Campana"]] if not df.empty else df


def _mostrar_campanas(df: pd.DataFrame) -> None:
    for i, r in enumerate(df.itertuples(index=False), 1):
        print(f"  {i}) Campaña {r.idCampana} · {r.Campana}  (cartera {r.idCartera} - {r.Cartera})")


def periodo_campana(conn, id_campana: int):
    """Fecha de inicio y fin de la campaña en Crm_Sistema (campana.fecha_inicio / fecha_fin)."""
    df = consultar(conn, "SELECT fecha_inicio, fecha_fin FROM campana WHERE idCampana = %s", (id_campana,))
    inicio = pd.to_datetime(df["fecha_inicio"].iloc[0], errors="coerce") if not df.empty else pd.NaT
    fin = pd.to_datetime(df["fecha_fin"].iloc[0], errors="coerce") if not df.empty else pd.NaT
    if pd.isna(inicio) or pd.isna(fin) or inicio > fin:
        sys.exit(f"ERROR: la campaña {id_campana} no tiene fecha de inicio y fin válidas en Crm_Sistema; "
                 "no se puede comprobar que las fechas del informe sean de la campaña activa.")
    return inicio.normalize(), fin.normalize()


def fuera_de_campana(desde, hasta, ctx: dict) -> str:
    """Mensaje si el rango no cae dentro de la campaña activa; "" si está bien o si no aplica (Cartera_G)."""
    inicio, fin = ctx.get("inicio"), ctx.get("fin")
    if inicio is None or fin is None or (inicio <= desde and hasta <= fin):
        return ""
    cual = "elegida" if ctx.get("elegida") else "activa"
    return (f"Las fechas {fecha_txt(desde)} al {fecha_txt(hasta)} están fuera de la campaña {cual} "
            f"{ctx['campanas'][0]} · {ctx['detalle'].iloc[0]['Campana']} ({fecha_txt(inicio)} al {fecha_txt(fin)}). "
            f"El informe solo se hace dentro de la campaña {cual}.")


def fechas_en_campana(desde, hasta, hoy: pd.Timestamp, ctx: dict):
    """Fechas del informe dentro de la campaña activa (Analista, 2026-10-31).

    Con --desde/--hasta (o DESDE/HASTA de la cabecera) se detiene si no cumplen. Si se preguntan, las vuelve a
    pedir hasta 3 veces (sin consola, ENTER toma los valores por defecto: así no queda en un bucle).
    """
    if desde is not None:
        error = fuera_de_campana(desde, hasta, ctx)
        if error:
            sys.exit(f"ERROR: {error}")
        return desde, hasta
    for _ in range(3):
        desde, hasta = pedir_fechas(hoy)
        error = fuera_de_campana(desde, hasta, ctx)
        if not error:
            return desde, hasta
        print(f"  {error} Vuelve a ingresarlas.")
    sys.exit("ERROR: las fechas no están dentro de la campaña activa (3 intentos).")


def resolver_campanas(conn, clave: str, env: dict, id_campana=None) -> dict:
    """Busca la campaña activa de la cartera (o la campaña pedida, si se da id_campana). Devuelve el contexto para
    las consultas. Elegir una campaña pasada solo vale en Crm_Sistema (Analista, 2026-11-02); las fechas deben caer dentro de
    esa campaña."""
    cfg = CARTERAS[clave]
    if cfg["bd"] == "crm_sistema" and id_campana:
        df = campana_elegida(conn, cfg["cartera_id"], int(id_campana))
        if df.empty:
            sys.exit(f"ERROR: la campaña {id_campana} no es de la cartera {cfg['cartera_id']} ({cfg['nombre']}) "
                     "o está eliminada en Crm_Sistema.")
        print(f"\nCampaña elegida de {cfg['nombre']}:")
        _mostrar_campanas(df)
        inicio, fin = periodo_campana(conn, int(id_campana))
        print(f"  Periodo de la campaña: {fecha_txt(inicio)} al {fecha_txt(fin)}")
        return {"bd": "crm_sistema", "nombre": cfg["nombre"], "campanas": [int(id_campana)],
                "cartera_ids": [cfg["cartera_id"]], "detalle": df, "entidad": cfg.get("entidad", "prefijos"),
                "inicio": inicio, "fin": fin, "elegida": True}
    if cfg["bd"] == "crm_sistema":
        df = campanas_activas(conn, cfg["cartera_id"])
        if df.empty:
            sys.exit(f"ERROR: la cartera {cfg['cartera_id']} ({cfg['nombre']}) no tiene campañas activas.")
        print(f"\nCampaña(s) activa(s) de {cfg['nombre']}:")
        _mostrar_campanas(df)
        if len(df) > 1:   # Analista 2026-10-31: debe haber una sola campaña activa; dos o más es un error
            lista = ", ".join(f"{r.idCampana} ({r.Campana})" for r in df.itertuples(index=False))
            sys.exit(f"ERROR: la cartera {cfg['cartera_id']} ({cfg['nombre']}) tiene {len(df)} campañas activas: "
                     f"{lista}. Debe haber una sola activa en Crm_Sistema; no se genera el informe.")
        inicio, fin = periodo_campana(conn, int(df["idCampana"].iloc[0]))
        print(f"  Periodo de la campaña: {fecha_txt(inicio)} al {fecha_txt(fin)}")
        return {"bd": "crm_sistema", "nombre": cfg["nombre"], "campanas": df["idCampana"].astype(int).tolist(),
                "cartera_ids": [cfg["cartera_id"]], "detalle": df, "entidad": cfg.get("entidad", "prefijos"),
                "inicio": inicio, "fin": fin}

    # Cartera_G: campañas activas de su propia BD
    df = campanas_activas(conn)
    if df.empty:
        respaldo = os.environ.get("CARTERA_G_CAMPANA_ID") or env.get("CARTERA_G_CAMPANA_ID") or "25"
        print(f"\nAviso: no hay campañas marcadas como activas en la BD de Cartera_G; "
              f"se usa CARTERA_G_CAMPANA_ID = {respaldo}.")
        df = consultar(conn, """
            SELECT ca.idCampana, ca.Cartera_id AS idCartera, c.nombre AS Cartera, ca.nombre AS Campana
            FROM campana ca INNER JOIN cartera c ON c.idCartera = ca.Cartera_id
            WHERE ca.idCampana = %s
        """, (int(respaldo),))
        if df.empty:
            sys.exit(f"ERROR: la campaña {respaldo} no existe en la BD de Cartera_G.")
    print("\nCampaña(s) activa(s) en la BD de Cartera_G:")
    _mostrar_campanas(df)
    if len(df) > 1:
        while True:
            txt = _input("¿Cuál uso? (números separados por coma, T = todas): ").upper()
            if txt in ("T", "TODAS"):
                break
            try:
                nums = sorted({int(x) for x in txt.replace(" ", "").split(",") if x})
            except ValueError:
                nums = []
            if nums and all(1 <= n <= len(df) for n in nums):
                df = df.iloc[[n - 1 for n in nums]]
                break
            print(f"  Elige números entre 1 y {len(df)}, o T.")
    txt = os.environ.get("CARTERA_G_GESTOR_IDS") or env.get("CARTERA_G_GESTOR_IDS") or CARTERA_G_GESTORES_DEFECTO
    try:
        gestores = [int(x) for x in txt.replace(" ", "").split(",") if x]
    except ValueError:
        sys.exit(f"ERROR: CARTERA_G_GESTOR_IDS no válido: {txt!r}. Usa números separados por coma, ej. 28,195")
    if gestores:
        print(f"Gestores de Cartera_G incluidos: {', '.join(map(str, gestores))}")
    return {"bd": "cartera_g", "nombre": cfg["nombre"], "campanas": df["idCampana"].astype(int).tolist(),
            "gestores": gestores,
            "cartera_ids": sorted(df["idCartera"].astype(int).unique().tolist()), "detalle": df}


# --------------------------------------------------------------------------- #
# Parámetros
# --------------------------------------------------------------------------- #
def parsear_agentes(spec, nombres_hoja: dict, etiqueta: str) -> dict:
    """Devuelve {id: nombre} respetando el orden dado. Acepta str, dict o lista."""
    pares = []
    if isinstance(spec, str):
        for item in spec.split(","):
            item = item.strip()
            if not item:
                continue
            id_txt, _, nombre = item.partition(":")
            pares.append((id_txt, nombre))
    elif isinstance(spec, dict):
        pares = [(k, v) for k, v in spec.items()]
    elif isinstance(spec, (list, tuple)):
        pares = [(str(i), "") for i in spec]
    else:
        sys.exit(f"ERROR: formato de agentes no válido para '{etiqueta}'.")

    resultado = {}
    for id_txt, nombre in pares:
        try:
            ident = int(str(id_txt).strip())
        except ValueError:
            sys.exit(f"ERROR: ID de agente no numérico en '{etiqueta}': {id_txt!r}")
        if ident in resultado:
            sys.exit(f"ERROR: el ID {ident} está repetido en el grupo '{etiqueta}'.")
        nombre = (nombre or "").strip() or nombres_hoja.get(ident) or f"Agente {ident}"
        resultado[ident] = nombre
    return resultado


def grupo_campana(datos: dict) -> dict:
    """Un solo grupo "Fabricación" con los ejecutivos asignados a la campaña activa.
    Orden: los que tuvieron más gestiones primero; los sin actividad al final."""
    asignados = datos["agentes_campana"]
    actividad = pd.concat([datos["G"]["agente"], datos["K"]["agente"], datos["P"]["agente"]]).value_counts()
    ids = sorted(asignados, key=lambda i: (-int(actividad.get(i, 0)), datos["nombres"].get(i, "")))
    return {"fabricacion": {"clave": "fabricacion", "nombre": GRUPOS_DEFECTO["fabricacion"],
                            "agentes": {int(i): datos["nombres"].get(int(i)) or f"Agente {int(i)}" for i in ids}}}


def resolver_grupos(args, nombres_hoja: dict, modo: str = "config", datos: dict = None) -> dict:
    cfg = {}
    if args.config:
        try:
            cfg = json.loads(Path(args.config).read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as e:
            sys.exit(f"ERROR: no se pudo leer --config: {e}")

    cli = {
        "formacion": (args.formacion, args.nombre_formacion, FORMACION),
        "fabricacion": (args.fabricacion, args.nombre_fabricacion, FABRICACION),
    }
    hay_cli_o_json = bool(args.config or args.formacion or args.fabricacion)
    if modo == "campana" and not hay_cli_o_json:
        grupos = grupo_campana(datos)
        if not grupos["fabricacion"]["agentes"]:
            sys.exit("ERROR: la campaña no tiene ejecutivos asignados (campana_gestor): no se genera informe.")
        return grupos
    grupos = {}
    for clave, (spec_cli, nombre_cli, base) in cli.items():
        c = cfg.get(clave) or {}
        # Prioridad: línea de comandos > JSON > constantes del script
        # (las constantes del script no se mezclan si se indicó algún grupo por CLI/JSON)
        spec = spec_cli or c.get("agentes") or (None if hay_cli_o_json else base.get("agentes"))
        if not spec:
            continue
        nombre = nombre_cli or c.get("nombre") or base.get("nombre") or GRUPOS_DEFECTO[clave]
        grupos[clave] = {"clave": clave, "nombre": nombre, "agentes": parsear_agentes(spec, nombres_hoja, clave)}

    if not grupos:
        sys.exit("ERROR: indica al menos un grupo (--formacion y/o --fabricacion, o --config).")

    if len(grupos) == 2:
        comunes = sorted(set(grupos["formacion"]["agentes"]) & set(grupos["fabricacion"]["agentes"]))
        if comunes:
            sys.exit(
                "ERROR: un ID no puede estar en los dos grupos. "
                f"IDs repetidos entre formación y fabricación: {', '.join(map(str, comunes))}"
            )
    return grupos


def parsear_fecha(texto: str, nombre: str) -> pd.Timestamp:
    f = leer_fecha(texto)
    if f is None:
        sys.exit(f"ERROR: {nombre} debe tener formato DD/MM/AAAA o AAAA-MM-DD (recibido: {texto!r}).")
    return f


# --------------------------------------------------------------------------- #
# Cálculo de KPIs
# --------------------------------------------------------------------------- #
def calcular_kpis(g, k, p, mismo_dia: bool = False) -> dict:
    """KPIs sobre los tres subconjuntos. Los distintos se cuentan siempre sobre el subconjunto recibido."""
    gestiones = len(g)
    clientes = g["Deudor_id"].nunique()
    contactados = g.loc[g["estado_contabilidad"] == CONTACTADO, "Deudor_id"].nunique()
    promesas = k["Deudor_id"].nunique()
    monto = float(k["monto"].sum())
    pagos = p["Deudor_id"].nunique()
    recaudo = float(p["importe"].sum())

    if mismo_dia:
        pares = set(zip(k["Deudor_id"], k["fecha"])) & set(zip(p["Deudor_id"], p["fecha"]))
        cierre_n = len({d for d, _ in pares})
    else:
        cierre_n = len(set(k["Deudor_id"]) & set(p["Deudor_id"]))

    def div(a, b):
        return a / b if b else None

    return {
        "gestiones": gestiones,
        "clientes": clientes,
        "contactados": contactados,
        "contactabilidad": div(contactados, clientes),
        "intensidad": div(gestiones, clientes),
        "conversion": div(promesas, contactados),
        "promesas": promesas,
        "monto": monto,
        "cierre": div(cierre_n, contactados),
        "pagos": pagos,
        "recaudo": recaudo,
        "ticket": div(recaudo, pagos),
        "activo": gestiones > 0 or promesas > 0 or pagos > 0,
    }


def construir_arbol(g, k, p, col_main, vals_main, col_sub, vals_sub, etq_main, etq_sub) -> list:
    filas = []
    for vm in vals_main:
        gm, km, pm = (df[df[col_main] == vm] for df in (g, k, p))
        kpm = calcular_kpis(gm, km, pm)
        if not kpm["activo"]:
            continue
        hijos = []
        for vs in vals_sub:
            gs, ks, ps = (df[df[col_sub] == vs] for df in (gm, km, pm))
            kps = calcular_kpis(gs, ks, ps)
            if kps["activo"]:
                hijos.append({"label": etq_sub(vs), "k": kps})
        filas.append({"label": etq_main(vm), "k": kpm, "hijos": hijos})
    return filas


def arbol_fecha_ejecutivo_origen(g, k, p, dias, ids_activos, agente_txt) -> list:
    """«Por fecha y ejecutivo» con un tercer nivel: de qué origen vino lo que hizo cada asesor cada día (ANALISIS-030).

    Día y asesor se calculan igual que siempre. Los pagos no tienen origen: en las filas de origen van como «—».
    Una gestión sin origen registrado (NULL) va a «Sin origen»: así los orígenes siempre suman al asesor.
    """
    g, k = (df.assign(origen=df["origen"].fillna(0)) for df in (g, k))
    origen_txt = lambda o: ORIGENES.get(int(o), f"Origen {int(o)}")
    presentes = set(g["origen"].astype(int)) | set(k["origen"].astype(int))
    origenes = [o for o in ORIGENES if o in presentes] + sorted(o for o in presentes if o not in ORIGENES)
    filas = construir_arbol(g, k, p, "fecha", dias, "agente", ids_activos,
                            lambda d: d.strftime("%d/%m/%Y"), agente_txt)
    activo = lambda dfs: calcular_kpis(*dfs)["activo"]   # el mismo filtro de filas que construir_arbol
    dias_activos = [d for d in dias if activo(df[df["fecha"] == d] for df in (g, k, p))]
    for fila, dia in zip(filas, dias_activos):
        gd, kd, pdia = (df[df["fecha"] == dia] for df in (g, k, p))
        activos = [a for a in ids_activos if activo(df[df["agente"] == a] for df in (gd, kd, pdia))]
        for hijo, agente in zip(fila["hijos"], activos):
            ga, ka, pa = (df[df["agente"] == agente] for df in (gd, kd, pdia))
            nietos = []
            for o in origenes:
                ko = calcular_kpis(ga[ga["origen"] == o], ka[ka["origen"] == o], pa[pa["origen"] == o])
                if ko["activo"]:
                    for c in ("pagos", "recaudo", "cierre", "ticket"):
                        ko[c] = None
                    nietos.append({"label": origen_txt(o), "k": ko})
            hijo["hijos"] = nietos
    return filas


def orden_cosechas(g, k, p) -> list:
    """Cartera_C: las cosechas con más gestiones del grupo primero (empate: por nombre); las que solo tienen
    promesas o pagos, después; «Sin cosecha» y «Otros» al final."""
    cuenta = {e: 0 for df in (k, p) for e in df["entidad"].unique()}
    cuenta.update({e: int(n) for e, n in g["entidad"].value_counts().items()})
    finales = [SIN_COSECHA, "Otros"]
    orden = [e for e, _ in sorted(cuenta.items(), key=lambda x: (-x[1], x[0])) if e not in finales]
    return orden + [e for e in finales if e in cuenta]


def calcular_grupo(grupo: dict, datos: dict, desde, hasta) -> dict:
    ids = list(grupo["agentes"])
    nombres = grupo["agentes"]

    def filtrar(df):
        m = df["agente"].isin(ids) & (df["fecha"] >= desde) & (df["fecha"] <= hasta)
        return df[m]

    g, k, p = filtrar(datos["G"]), filtrar(datos["K"]), filtrar(datos["P"])

    dias = sorted(set(g["fecha"]) | set(k["fecha"]) | set(p["fecha"]))
    activos = set(g["agente"]) | set(k["agente"]) | set(p["agente"])
    sin_actividad = [nombres[i] for i in ids if i not in activos]
    ids_activos = [i for i in ids if i in activos]

    agente_txt = lambda i: nombres[i]
    ent_orden = orden_cosechas(g, k, p) if datos.get("por_cosecha") else ENT_ORDEN
    t1 = construir_arbol(g, k, p, "entidad", ent_orden, "rango", RANGO_ORDEN, str, str)
    if datos.get("con_origen"):   # tercer nivel: de qué origen vino lo que hizo cada asesor cada día
        t2 = arbol_fecha_ejecutivo_origen(g, k, p, dias, ids_activos, agente_txt)
    else:
        t2 = construir_arbol(g, k, p, "fecha", dias, "agente", ids_activos,
                             lambda d: d.strftime("%d/%m/%Y"), agente_txt)
    t3 = construir_arbol(g, k, p, "agente", ids_activos, "rango", RANGO_ORDEN, agente_txt, str)

    total = calcular_kpis(g, k, p)
    totales = [
        {"label": "Total", "k": total},
        {"label": "Total", "k": calcular_kpis(g, k, p, mismo_dia=True)},
        {"label": "Total", "k": total},
    ]
    tablas = [
        {"id": tid, "hoja": hoja, "col": col, "filas": filas, "total": tot}
        for (tid, hoja, col), filas, tot in zip(NOMBRES_TABLAS, (t1, t2, t3), totales)
    ]
    if datos.get("por_cosecha"):   # Cartera_C: la primera tabla es por cosecha
        tablas[0].update(hoja="Cosecha y rango", col="Cosecha / Rango de capital",
                         titulo="Por cosecha y rango de capital")
    if datos.get("con_origen"):
        tablas[1].update(hoja="Fecha, ejecutivo y origen", col="Fecha / Ejecutivo / Origen",
                         titulo="Por fecha, ejecutivo y origen")
    tablas = [tablas[1], tablas[0], tablas[2]]   # Analista (2026-10-31): la tabla por fecha y ejecutivo va primero
    return {
        "grupo": grupo,
        "tablas": tablas,
        "con_origen": bool(datos.get("con_origen")),
        "total": total,
        "ultimo_dia": dias[-1] if dias else None,
        "sin_actividad": sin_actividad,
        "desde": desde,
        "hasta": hasta,
        "cartera": "",
        "campanas": "",
    }


# --------------------------------------------------------------------------- #
# Formato y notas (compartidos por HTML y Excel)
# --------------------------------------------------------------------------- #
def formatear(valor, tipo: str) -> str:
    if valor is None:
        return "—"
    if tipo == "int":
        return f"{valor:,.0f}"
    if tipo == "pct0":
        return f"{valor:.0%}"
    if tipo == "pct1":
        return f"{valor:.1%}"
    if tipo == "dec2":
        return f"{valor:,.2f}"
    return f"S/ {valor:,.0f}"


def _mezclar(a: str, b: str, t: float) -> str:
    ra, rb = (tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) for c in (a, b))
    return "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(ra, rb))


def color_escala(valor, maximo):
    """(fondo, texto) en la escala 0 = rojo, mitad = ámbar, máximo = verde; None si no hay valor."""
    if valor is None:
        return None
    t = min(max(valor / maximo, 0.0), 1.0) if maximo and maximo > 0 else 0.0
    fondo = _mezclar(SEM_ROJO, SEM_AMBAR, t / 0.5) if t <= 0.5 else _mezclar(SEM_AMBAR, SEM_VERDE, (t - 0.5) / 0.5)
    r, g, b = (int(fondo[i:i + 2], 16) for i in (0, 2, 4))
    texto = SEM_TEXTO_OSCURO if 0.299 * r + 0.587 * g + 0.114 * b > 140 else SEM_TEXTO_CLARO
    return fondo, texto


def _semaforo_nivel(filas: list) -> None:
    """Pone fila["sem"] = {clave: (fondo, texto, detalle)} comparando las filas de un mismo nivel."""
    tipos = {c: t for c, _, t in KPI_COLUMNAS}
    for clave in SEMAFORO:
        vals = [f["k"][clave] for f in filas if f["k"].get(clave) is not None]
        maximo = max(vals) if vals else None
        for f in filas:
            col = color_escala(f["k"].get(clave), maximo)
            if col:
                detalle = f"Máximo de la columna: {formatear(maximo, tipos[clave])}"
                f.setdefault("sem", {})[clave] = (*col, detalle)


def aplicar_semaforo(tabla: dict) -> None:
    for f in [tabla["total"]] + tabla["filas"] + [h for f in tabla["filas"] for h in f["hijos"]]:
        f["sem"] = {}
    _semaforo_nivel(tabla["filas"])
    _semaforo_nivel([h for f in tabla["filas"] for h in f["hijos"]])
    nietos = [n for f in tabla["filas"] for h in f["hijos"] for n in h.get("hijos") or []]
    for n in nietos:
        n["sem"] = {}
    _semaforo_nivel(nietos)


def texto_semaforo():
    if not SEMAFORO:
        return None
    cols = ", ".join(h for c, h, _ in KPI_COLUMNAS if c in SEMAFORO)
    return (f"Semáforo ({cols}): escala de color por columna dentro de cada tabla; rojo = 0, ámbar = la mitad "
            "del máximo y verde = el valor más alto de la columna, con tonos intermedios. Las filas principales se "
            "comparan entre sí y las subfilas entre sí; la fila Total no se colorea.")


def fecha_txt(ts) -> str:
    return ts.strftime("%d/%m/%Y")


def notas_pie(res: dict) -> list[str]:
    ultimo, hasta = res["ultimo_dia"], res["hasta"]
    if ultimo is None:
        dia = "No hay datos en el período seleccionado."
    elif hasta > ultimo:
        dia = (f"Último día con datos: {fecha_txt(ultimo)}. El rango pedido llega hasta {fecha_txt(hasta)}; "
               "solo se muestran los días con datos.")
    else:
        dia = f"Último día con datos: {fecha_txt(ultimo)}."
    if res["sin_actividad"]:
        sin = ("Ejecutivos del grupo sin actividad en el período (no aparecen en las tablas): "
               + ", ".join(res["sin_actividad"]) + ".")
    else:
        sin = "Todos los ejecutivos del grupo tuvieron actividad en el período."
    notas = [
        "Definiciones: Gestiones = número de gestiones. Clientes gestionados = clientes distintos gestionados. "
        "Contactados = clientes distintos con contacto directo. Contactabilidad = Contactados ÷ Clientes gestionados. "
        "Intensidad = Gestiones ÷ Clientes gestionados. Promesas (clientes) = clientes distintos con promesa registrada. "
        "Conversión = Promesas ÷ Contactados. Monto prometido = suma de montos de las promesas. "
        "Cierre = clientes que prometieron y también pagaron ÷ Contactados. Pagos (clientes) = clientes distintos con pago. "
        "Recaudo = suma de importes pagados. Ticket = Recaudo ÷ Pagos (clientes).",
        "Cada fila principal se calcula con clientes distintos de su propio conjunto: un cliente tocado por más de un "
        "agente cuenta una sola vez en los totales (las subfilas no suman necesariamente la fila principal).",
        "En la tabla por fecha y ejecutivo, Cierre considera la promesa y el pago del mismo día; "
        "en las demás tablas, dentro de todo el período.",
        dia,
        sin,
    ]
    if res.get("con_origen"):
        notas.append("Origen (tercer nivel de «Por fecha, ejecutivo y origen») = módulo de Crm_Sistema desde el que se "
                     "registró la gestión (Marcador = predictivo, Estrategia, Alarmas, Búsqueda, etc.). Las promesas cuentan "
                     "en el origen de la gestión donde se registraron. Los pagos no están ligados a una gestión: en las "
                     "filas de origen se muestran con «—».")
    sem = texto_semaforo()
    if sem:
        notas.insert(1, sem)
    return notas


def texto_ejecutivos(grupo: dict) -> list:
    """Solo el nombre de cada ejecutivo."""
    return list(grupo["agentes"].values())


def rango_txt(res: dict) -> str:
    return f"{fecha_txt(res['desde'])} al {fecha_txt(res['hasta'])}"


# --------------------------------------------------------------------------- #
# HTML
# --------------------------------------------------------------------------- #
FUENTE = "font-family:Arial,Helvetica,sans-serif;"
BORDE = "border:1px solid #D9DFE8;"
TD = FUENTE + "font-size:12px;padding:5px 8px;" + BORDE
BG_HEAD, BG_MAIN, BG_TOTAL = "#2C3E54", "#E8EDF4", "#D5DEEA"
BTN = (FUENTE + "font-size:12px;padding:4px 10px;margin:0 6px 6px 0;border:1px solid #2C3E54;"
       "background-color:#FFFFFF;color:#2C3E54;border-radius:3px;cursor:pointer;display:none;")

JS = """(function () {
  var tables = document.querySelectorAll('table[data-kpi]');
  function setOpen(tr, open) {
    var rows = tr.parentNode.querySelectorAll('tr[data-parent="' + tr.getAttribute('data-id') + '"]');
    for (var i = 0; i < rows.length; i++) {
      rows[i].style.display = open ? '' : 'none';
      if (!open && rows[i].hasAttribute('data-id')) { setOpen(rows[i], false); }
    }
    var a = tr.querySelector('[data-arrow]');
    if (a) { a.textContent = open ? '\\u25BE' : '\\u25B8'; }
    tr.setAttribute('data-open', open ? '1' : '0');
  }
  function setAll(table, open) {
    var rows = table.querySelectorAll(open ? 'tr[data-id]' : 'tr[data-main]');
    for (var i = 0; i < rows.length; i++) { setOpen(rows[i], open); }
  }
  for (var t = 0; t < tables.length; t++) {
    (function (table) {
      var mains = table.querySelectorAll('tr[data-id]');
      for (var i = 0; i < mains.length; i++) {
        (function (tr) {
          tr.style.cursor = 'pointer';
          tr.onclick = function () { setOpen(tr, tr.getAttribute('data-open') !== '1'); };
        })(mains[i]);
      }
      setAll(table, false);
    })(tables[t]);
  }
  var btns = document.querySelectorAll('button[data-act]');
  for (var b = 0; b < btns.length; b++) {
    (function (btn) {
      btn.style.display = 'inline-block';
      btn.onclick = function () {
        var table = document.querySelector('table[data-kpi="' + btn.getAttribute('data-target') + '"]');
        setAll(table, btn.getAttribute('data-act') === 'expand');
      };
    })(btns[b]);
  }
})();"""


def _celdas_kpi(fila: dict, estilo: str) -> str:
    kpis, sem = fila["k"], fila.get("sem") or {}
    celdas = []
    for c, _, t in KPI_COLUMNAS:
        attr, extra = "", ""
        if c in sem:
            fondo, texto, detalle = sem[c]
            attr = f' bgcolor="#{fondo}" title="{html.escape(detalle)}"'
            extra = f"background-color:#{fondo};color:#{texto};font-weight:bold;"
        celdas.append(f'<td{attr} style="{estilo}{extra}text-align:right;white-space:nowrap;">'
                      f'{formatear(kpis[c], t)}</td>')
    return "".join(celdas)


def _leyenda_html() -> str:
    if not SEMAFORO:
        return ""
    chips = "".join(
        f'<span style="{FUENTE}font-size:11px;font-weight:bold;display:inline-block;padding:2px 8px;'
        f'background-color:#{f};color:#{t};">{n}</span>'
        for n, (f, t) in (("0", color_escala(0, 1)), ("mitad del máximo", color_escala(0.5, 1)),
                          ("máximo", color_escala(1, 1)))
    )
    cols = ", ".join(h for c, h, _ in KPI_COLUMNAS if c in SEMAFORO)
    return (f'<p style="{FUENTE}font-size:11px;color:#52606D;margin:0 0 16px 0;"><b>Semáforo</b> '
            f'({html.escape(cols)}): {chips} &nbsp;por columna en cada tabla; la fila Total no se colorea.</p>')


def _tabla_html(tabla: dict) -> str:
    aplicar_semaforo(tabla)
    tid = tabla["id"]
    esc = html.escape
    head = "".join(
        f'<th bgcolor="{BG_HEAD}" style="{TD}background-color:{BG_HEAD};color:#FFFFFF;font-weight:bold;'
        f'text-align:center;">{esc(h)}</th>'
        for h in [tabla["col"]] + [h for _, h, _ in KPI_COLUMNAS]
    )
    out = [
        f'<div style="margin:0 0 4px 0;">'
        f'<button type="button" data-act="expand" data-target="{tid}" style="{BTN}">Expandir todo</button>'
        f'<button type="button" data-act="collapse" data-target="{tid}" style="{BTN}">Contraer todo</button></div>',
        f'<div style="overflow-x:auto;"><table data-kpi="{tid}" border="0" cellpadding="0" cellspacing="0" '
        f'style="border-collapse:collapse;{FUENTE}font-size:12px;"><thead><tr>{head}</tr></thead><tbody>',
    ]
    estilo_main = TD + f"background-color:{BG_MAIN};font-weight:bold;"
    estilo_sub = TD + "background-color:#FFFFFF;"
    estilo_nieto = TD + "background-color:#F7F9FC;color:#3E4C59;"
    estilo_tot = TD + f"background-color:{BG_TOTAL};font-weight:bold;"
    for i, fila in enumerate(tabla["filas"]):
        rid = f"{tid}-{i}"
        flecha = '<span data-arrow="1" style="display:inline-block;width:16px;">▾</span>' if fila["hijos"] else ""
        out.append(
            f'<tr data-main="1" data-id="{rid}" data-open="1">'
            f'<td bgcolor="{BG_MAIN}" style="{estilo_main}text-align:left;white-space:nowrap;">{flecha}{esc(fila["label"])}</td>'
            f'{_celdas_kpi(fila, estilo_main)}</tr>'
        )
        for j, hijo in enumerate(fila["hijos"]):
            nietos = hijo.get("hijos") or []
            if not nietos:
                out.append(
                    f'<tr data-parent="{rid}">'
                    f'<td style="{estilo_sub}text-align:left;white-space:nowrap;padding-left:30px;">{esc(hijo["label"])}</td>'
                    f'{_celdas_kpi(hijo, estilo_sub)}</tr>'
                )
                continue
            hid = f"{rid}-{j}"   # tercer nivel (origen): el asesor también se despliega
            flecha_h = '<span data-arrow="1" style="display:inline-block;width:16px;">▾</span>'
            out.append(
                f'<tr data-parent="{rid}" data-id="{hid}" data-open="1">'
                f'<td style="{estilo_sub}text-align:left;white-space:nowrap;padding-left:14px;font-weight:bold;">'
                f'{flecha_h}{esc(hijo["label"])}</td>{_celdas_kpi(hijo, estilo_sub)}</tr>'
            )
            for nieto in nietos:
                out.append(
                    f'<tr data-parent="{hid}">'
                    f'<td style="{estilo_nieto}text-align:left;white-space:nowrap;padding-left:48px;">{esc(nieto["label"])}</td>'
                    f'{_celdas_kpi(nieto, estilo_nieto)}</tr>'
                )
    tot = tabla["total"]
    out.append(
        f'<tr><td bgcolor="{BG_TOTAL}" style="{estilo_tot}text-align:left;">{esc(tot["label"])}</td>'
        f'{_celdas_kpi(tot, estilo_tot)}</tr>'
    )
    out.append("</tbody></table></div>")
    return "\n".join(out)


def generar_html(res: dict, ruta: Path) -> None:
    ruta.write_text(html_informe(res), encoding="utf-8")


def html_informe(res: dict) -> str:
    """HTML completo del informe de un grupo (lo escriben generar_html y la página app_informe_kpis.py)."""
    grupo = res["grupo"]
    esc = html.escape
    ejecutivos = ", ".join(texto_ejecutivos(grupo))
    partes = [
        '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">'
        f'<title>KPIs de cierre · {esc(res["cartera"])} · {esc(grupo["nombre"])}</title></head>'
        f'<body style="{FUENTE}margin:16px;color:#1F2933;background-color:#FFFFFF;">',
        f'<h2 style="{FUENTE}font-size:18px;margin:0 0 6px 0;color:#2C3E54;">'
        f'KPIs de cierre · {esc(res["cartera"])} · {esc(grupo["nombre"])}</h2>',
        f'<p style="{FUENTE}font-size:12px;margin:0 0 3px 0;"><b>Cartera:</b> {esc(res["cartera"])}'
        f' · <b>Campaña:</b> {esc(res["campanas"])}</p>',
        f'<p style="{FUENTE}font-size:12px;margin:0 0 3px 0;"><b>Ejecutivos:</b> {esc(ejecutivos)}</p>',
        f'<p style="{FUENTE}font-size:12px;margin:0 0 {6 if SEMAFORO else 16}px 0;"><b>Período:</b> {rango_txt(res)}</p>',
        _leyenda_html(),
    ]
    titulos = {"t1": "Por entidad y rango de capital", "t2": "Por fecha y ejecutivo", "t3": "Por ejecutivo y rango de capital"}
    for tabla in res["tablas"]:
        partes.append(f'<h3 style="{FUENTE}font-size:14px;margin:18px 0 6px 0;color:#2C3E54;">{tabla.get("titulo") or titulos[tabla["id"]]}</h3>')
        partes.append(_tabla_html(tabla))
    notas = "".join(f'<p style="{FUENTE}font-size:11px;color:#52606D;margin:0 0 5px 0;">{esc(n)}</p>' for n in notas_pie(res))
    partes.append(f'<div style="margin-top:18px;">{notas}</div>')
    partes.append(f"<script>\n{JS}\n</script></body></html>")
    return "\n".join(partes)


# --------------------------------------------------------------------------- #
# Excel
# --------------------------------------------------------------------------- #
def _escribir_hoja(ws, tabla: dict) -> None:
    aplicar_semaforo(tabla)
    fuente = "Arial"
    borde = Side(style="thin", color="D9DFE8")
    bordes = Border(left=borde, right=borde, top=borde, bottom=borde)
    fill_head = PatternFill("solid", fgColor="1F3864")
    fill_main = PatternFill("solid", fgColor="E8EDF4")
    fill_tot = PatternFill("solid", fgColor="D5DEEA")

    ws.sheet_properties.outlinePr.summaryBelow = False

    for c, titulo in enumerate([tabla["col"]] + [h for _, h, _ in KPI_COLUMNAS], start=1):
        cel = ws.cell(row=1, column=c, value=titulo)
        cel.font = Font(name=fuente, bold=True, color="FFFFFF", size=10)
        cel.fill = fill_head
        cel.border = bordes
        cel.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 32

    def escribir(fila_xl, fila, estilo, nivel):
        label, kpis, sem = fila["label"], fila["k"], fila.get("sem") or {}
        cel = ws.cell(row=fila_xl, column=1, value=label)
        cel.font = Font(name=fuente, bold=estilo != "sub", size=10)
        cel.alignment = Alignment(horizontal="left", indent=2 * nivel)
        cel.border = bordes
        relleno = {"main": fill_main, "total": fill_tot}.get(estilo)
        if relleno:
            cel.fill = relleno
        for c, (clave, _, tipo) in enumerate(KPI_COLUMNAS, start=2):
            v = kpis[clave]
            cel = ws.cell(row=fila_xl, column=c, value="—" if v is None else v)
            cel.number_format = EXCEL_FORMATOS[tipo]
            cel.font = Font(name=fuente, bold=estilo != "sub", size=10)
            cel.alignment = Alignment(horizontal="right")
            cel.border = bordes
            if clave in sem:
                fondo, texto, _ = sem[clave]
                cel.fill = PatternFill("solid", fgColor=fondo)
                cel.font = Font(name=fuente, bold=True, size=10, color=texto)
            elif relleno:
                cel.fill = relleno
        if nivel:
            ws.row_dimensions[fila_xl].outlineLevel = nivel

    r = 2
    for fila in tabla["filas"]:
        escribir(r, fila, "main", 0)
        r += 1
        for hijo in fila["hijos"]:
            escribir(r, hijo, "sub", 1)
            r += 1
            for nieto in hijo.get("hijos") or []:   # tercer nivel (origen)
                escribir(r, nieto, "sub", 2)
                r += 1
    escribir(r, tabla["total"], "total", 0)

    ws.column_dimensions["A"].width = 30
    for c, (_, h, _) in enumerate(KPI_COLUMNAS, start=2):
        ws.column_dimensions[get_column_letter(c)].width = max(13, min(20, len(h) + 3))
    ws.freeze_panes = "B2"


def generar_excel(res: dict, ruta: Path) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    for tabla in res["tablas"]:
        _escribir_hoja(wb.create_sheet(tabla["hoja"]), tabla)

    ws = wb.create_sheet("Notas")
    ws["A1"] = f"KPIs de cierre · {res['cartera']} · {res['grupo']['nombre']}"
    ws["A1"].font = Font(name="Arial", bold=True, size=12)
    ws["A2"] = "Ejecutivos: " + ", ".join(texto_ejecutivos(res["grupo"]))
    ws["A3"] = f"Período: {rango_txt(res)}"
    ws["A4"] = f"Cartera: {res['cartera']} · Campaña: {res['campanas']}"
    for i, nota in enumerate(notas_pie(res), start=5):
        ws.cell(row=i, column=1, value=nota).alignment = Alignment(wrap_text=True, vertical="top")
    for row in ws.iter_rows():
        for cel in row:
            if cel.row != 1:
                cel.font = Font(name="Arial", size=10)
    ws.column_dimensions["A"].width = 120
    wb.save(ruta)


# --------------------------------------------------------------------------- #
# Validación en consola
# --------------------------------------------------------------------------- #
def validar_grupo(res: dict, datos: dict) -> bool:
    grupo, tot = res["grupo"], res["total"]
    ids = list(grupo["agentes"])
    P = datos["P"]
    m = P["agente"].isin(ids) & (P["fecha"] >= res["desde"]) & (P["fecha"] <= res["hasta"])
    recaudo_directo = float(P.loc[m, "importe"].sum())
    t_entidad = next(t for t in res["tablas"] if t["id"] == "t1")   # tabla por entidad (o por cosecha)
    gest_entidad = sum(f["k"]["gestiones"] for f in t_entidad["filas"])

    print(f"\n=== {grupo['nombre']} ===")
    print("  Ejecutivos:")
    for t in texto_ejecutivos(grupo):
        print(f"    - {t}")
    for clave, etq, tipo in [("gestiones", "Gestiones", "int"), ("clientes", "Clientes gestionados", "int"),
                             ("contactados", "Contactados", "int"), ("promesas", "Promesas (clientes)", "int"),
                             ("monto", "Monto prometido", "money"), ("pagos", "Pagos (clientes)", "int"),
                             ("recaudo", "Recaudo", "money")]:
        print(f"  {etq:<22}{formatear(tot[clave], tipo):>14}")

    ok1 = gest_entidad == tot["gestiones"]
    ok2 = abs(recaudo_directo - tot["recaudo"]) < 0.005
    print(f"  [{'OK' if ok1 else 'FALLA'}] Gestiones por entidad ({gest_entidad:,}) vs total del grupo ({tot['gestiones']:,})")
    print(f"  [{'OK' if ok2 else 'FALLA'}] Recaudo del total (S/ {tot['recaudo']:,.2f}) vs suma de importe en Pagos "
          f"filtrado (S/ {recaudo_directo:,.2f})")
    sin = ", ".join(res["sin_actividad"]) or "ninguno"
    print(f"  Agentes sin actividad: {sin}")
    if res["ultimo_dia"] is not None and res["hasta"] > res["ultimo_dia"]:
        print(f"  Aviso: --hasta ({fecha_txt(res['hasta'])}) es posterior al último día con datos ({fecha_txt(res['ultimo_dia'])}).")
    return ok1 and ok2


def imprimir_resumen(resultados: dict) -> None:
    claves = list(resultados)
    nombres = [resultados[c]["grupo"]["nombre"] for c in claves]
    filas = [("Gestiones", "gestiones", "int"), ("Clientes gestionados", "clientes", "int"),
             ("Contactados", "contactados", "int"), ("Contactabilidad", "contactabilidad", "pct0"),
             ("Intensidad", "intensidad", "dec2"), ("Promesas (clientes)", "promesas", "int"),
             ("Conversión", "conversion", "pct1"), ("Monto prometido", "monto", "money"),
             ("Cierre", "cierre", "pct1"), ("Pagos (clientes)", "pagos", "int"),
             ("Recaudo", "recaudo", "money"), ("Ticket", "ticket", "money")]
    w = max([len(n) for n in nombres] + [14]) + 2
    print("\n=== Resumen de totales ===")
    print(f"  {'KPI':<22}" + "".join(f"{n:>{w}}" for n in nombres))
    print("  " + "-" * (22 + w * len(nombres)))
    for etq, clave, tipo in filas:
        print(f"  {etq:<22}" + "".join(f"{formatear(resultados[c]['total'][clave], tipo):>{w}}" for c in claves))


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def crear_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Genera informes de KPIs de cierre por grupo de ejecutivos.")
    ap.add_argument("--formacion", help='IDs del grupo de formación: "310:Nombre,313:Nombre" o "310,313".')
    ap.add_argument("--fabricacion", help="IDs del grupo de fabricación (mismo formato).")
    ap.add_argument("--nombre-formacion", help=f"Título del informe (def.: {GRUPOS_DEFECTO['formacion']}).")
    ap.add_argument("--nombre-fabricacion", help=f"Título del informe (def.: {GRUPOS_DEFECTO['fabricacion']}).")
    ap.add_argument("--cartera", help=f"Cartera sin preguntar: {', '.join(CARTERAS)} (o su nombre, ej. cod_ax-cartera_a).")
    ap.add_argument("--campana", type=int, help="ID de una campaña de la cartera (activa o pasada) en vez de la "
                                                "activa. Solo Crm_Sistema.")
    ap.add_argument("--desde", help="Fecha inicial DD/MM/AAAA o AAAA-MM-DD, inclusive (si no, se pregunta).")
    ap.add_argument("--hasta", help="Fecha final DD/MM/AAAA o AAAA-MM-DD, inclusive (si no, se pregunta).")
    ap.add_argument("--config", help="JSON con grupos, nombres y agentes. La línea de comandos tiene prioridad.")
    ap.add_argument("--salida", help=f"Carpeta de salida (def.: {SALIDA}).")
    return ap


def ruta_script(ruta: str) -> Path:
    """Las rutas relativas de la configuración se resuelven respecto a la carpeta del script."""
    p = Path(ruta)
    return p if p.is_absolute() else Path(__file__).resolve().parent / p


def calcular_informe(clave: str, desde, hasta, args, hoy=None, id_campana=None) -> dict:
    """Consulta y calcula el informe de una cartera (lo usan main() y la página app_informe_kpis.py).

    Con desde/hasta en None, las fechas se preguntan en la consola (fechas_en_campana).
    """
    hoy = hoy if hoy is not None else pd.Timestamp.today().normalize()
    cfg_cartera = CARTERAS[clave]
    conn, base, env = conectar(cfg_cartera["bd"])
    try:
        ctx = resolver_campanas(conn, clave, env, id_campana)
        desde, hasta = fechas_en_campana(desde, hasta, hoy, ctx)
        print(f"\nConsultando {base} · {cfg_cartera['nombre']} · {fecha_txt(desde)} al {fecha_txt(hasta)}")
        datos = cargar_datos(conn, desde, hasta, ctx)
    finally:
        conn.close()
    grupos = resolver_grupos(args, datos["nombres"], cfg_cartera["grupos"], datos)
    campanas_txt = ", ".join(f"{r.idCampana} ({r.Campana})" for r in ctx["detalle"].itertuples(index=False))
    resultados = {}
    for clave_g, grupo in grupos.items():
        res = calcular_grupo(grupo, datos, desde, hasta)
        res["cartera"], res["campanas"] = cfg_cartera["nombre"], campanas_txt
        resultados[clave_g] = res
    return {"clave": clave, "cfg": cfg_cartera, "ctx": ctx, "datos": datos, "desde": desde, "hasta": hasta,
            "resultados": resultados}


def exportar_informe(inf: dict, salida: Path):
    """Escribe el HTML y el Excel de cada grupo en `salida` y valida. Devuelve (archivos, todo_ok)."""
    salida.mkdir(parents=True, exist_ok=True)
    etiqueta = inf["cfg"]["nombre"].upper().replace(" ", "-")
    archivos, todo_ok = [], True
    for clave_g, res in inf["resultados"].items():
        base_archivo = f"informe_{clave_g}_{etiqueta}"
        generar_html(res, salida / f"{base_archivo}.html")
        generar_excel(res, salida / f"{base_archivo}.xlsx")
        archivos.append(base_archivo)
        todo_ok &= validar_grupo(res, inf["datos"])
    return archivos, todo_ok


def main(argv=None) -> int:
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    args = crear_parser().parse_args(argv)
    # La línea de comandos tiene prioridad; luego la configuración del script; si no, se pregunta.
    hoy = pd.Timestamp.today().normalize()
    clave = clave_cartera(args.cartera) if args.cartera else elegir_cartera()

    txt_desde, txt_hasta = args.desde or DESDE, args.hasta or HASTA
    if txt_desde or txt_hasta:
        desde = parsear_fecha(txt_desde, "--desde") if txt_desde else hoy.replace(day=1)
        hasta = parsear_fecha(txt_hasta, "--hasta") if txt_hasta else hoy
        if desde > hasta:
            sys.exit("ERROR: --desde es posterior a --hasta.")
    else:
        desde = hasta = None   # se preguntan después de ver la campaña activa

    inf = calcular_informe(clave, desde, hasta, args, hoy, getattr(args, "campana", None))
    salida = Path(args.salida) if args.salida else ruta_script(SALIDA)
    archivos, todo_ok = exportar_informe(inf, salida)

    imprimir_resumen(inf["resultados"])
    print(f"\nArchivos generados en: {salida.resolve()}")
    for base_archivo in archivos:
        print(f"  {base_archivo}.html / {base_archivo}.xlsx")
    return 0 if todo_ok else 1


if __name__ == "__main__":
    sys.exit(main())