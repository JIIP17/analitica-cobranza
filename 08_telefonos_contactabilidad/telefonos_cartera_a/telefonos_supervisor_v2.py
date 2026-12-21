from datetime import datetime

import pandas as pd
import numpy as np
from sqlalchemy import create_engine
from urllib.parse import quote_plus
import sys
import os

# ─────────────────────────────────────────────
# CONEXIONES A BASES DE DATOS
# ─────────────────────────────────────────────
# Las credenciales se leen de un archivo .env junto a este script.
# NUNCA escribirlas acá: el archivo se comparte, se sube a SharePoint o
# se copia a otra máquina, y la clave queda expuesta.
#
# Contenido esperado del .env:
#
#   DB_HOST=servidor-bd-2
#   DB_PUERTO=3306
#   DB_USUARIO=...
#   DB_CLAVE=<OCULTO>
#   DB_NOMBRE=bd_crm
#
def _cargar_env() -> dict:
    """Lee el .env ubicado junto al script. Sin dependencias externas."""
    ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    datos = {}
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as f:
            for linea in f:
                linea = linea.strip()
                if linea and not linea.startswith("#") and "=" in linea:
                    k, v = linea.split("=", 1)
                    datos[k.strip()] = v.strip().strip('"').strip("'")
    # Las variables de entorno del sistema tienen prioridad sobre el archivo
    for k in list(datos) + ["DB_HOST", "DB_PUERTO", "DB_USUARIO",
                            "DB_CLAVE", "DB_NOMBRE"]:
        if os.environ.get(k):
            datos[k] = os.environ[k]
    return datos


def _url(cfg: dict, usuario: str, clave: str, base: str) -> str:
    faltan = [k for k in (usuario, clave, base, "DB_HOST") if not cfg.get(k)]
    if faltan:
        print(f"❌ Faltan datos de conexión en el .env: {', '.join(faltan)}")
        print(f"   Crear el archivo .env junto a este script (ver encabezado).")
        sys.exit(1)
    return (f"mysql+pymysql://{cfg[usuario]}:{quote_plus(cfg[clave])}"
            f"@{cfg['DB_HOST']}:{cfg.get('DB_PUERTO', '3306')}/{cfg[base]}"
            f"?charset=utf8mb4")


_CFG = _cargar_env()
DB_CRM_SISTEMA = _url(_CFG, "DB_USUARIO", "DB_CLAVE", "DB_NOMBRE")

# ─────────────────────────────────────────────
# CARTERAS A GESTIONAR (Desde el Maestro)
# ─────────────────────────────────────────────
try:
    carteras_str = sys.argv[2]
    CARTERAS_ACTIVAS = tuple(map(int, carteras_str.split(',')))
except IndexError:
    print("❌ Error: No se proporcionaron las carteras. Ejecuta desde el maestro.")
    sys.exit(1)

# ─────────────────────────────────────────────
# RUTA DE LA BASE MENSUAL DE TELÉFONOS
# ─────────────────────────────────────────────
ruta_actual  = os.path.dirname(os.path.abspath(__file__))
carpeta_base = os.path.join(ruta_actual, "_base------------------_telefonos2")
nombre_base  = f"telefonos_base_{carteras_str.replace(',', '-')}.xlsx"
ruta_base    = os.path.join(carpeta_base, nombre_base)


# ─────────────────────────────────────────────
# 0. CAMPAÑAS VIGENTES
# ─────────────────────────────────────────────
def get_campanas(carteras: tuple) -> pd.DataFrame:
    filtro_sql = f"({', '.join(map(str, carteras))})"
    engine = create_engine(DB_CRM_SISTEMA)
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


# ─────────────────────────────────────────────
# 1. TELÉFONOS + CLIENTES — LECTURA DESDE BASE MENSUAL
# ─────────────────────────────────────────────
def cargar_base_telefonos() -> pd.DataFrame:
    if not os.path.exists(ruta_base):
        print(f"❌ No se encontró la base de teléfonos para las carteras '{carteras_str}'.")
        print(f"   Ruta esperada: {ruta_base}")
        print("   Ejecuta primero 'descargar_telefonos.py' con esta misma cartera.")
        sys.exit(1)
    df = pd.read_excel(ruta_base, dtype={"Doc_Cartera": str, "nrooperacion": str, "operacion": str})
    df["Doc_Cartera"] = df["Doc_Cartera"].str.strip()
    return df


# ─────────────────────────────────────────────
# 2. GESTIONES (siempre fresco — cambia seguido)
# ─────────────────────────────────────────────
def get_gestiones(campanas: tuple) -> pd.DataFrame:
    filtro_sql = f"({', '.join(map(str, campanas))})"
    engine = create_engine(DB_CRM_SISTEMA)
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
      AND gestion.fecha_gestion  >= '2026-04-01'
      AND gestion.fecha_gestion  <  DATE_ADD(CURDATE(), INTERVAL 1 DAY)
    GROUP BY
        deudor.documento
    """
    return pd.read_sql(query, engine)


# ─────────────────────────────────────────────
# 2b. PRIORIDAD Y SCORE DEL MODELO CARTERA_A (siempre fresco)
# ─────────────────────────────────────────────
# El modelo de la cartera 57 escribe cada día (antes de las 17:00) la prioridad P1–P4
# y el puntaje en obligacion.prioridad y obligacion.Score. Solo se toman de las
# campañas de la cartera 57; las demás carteras quedan vacías.
def get_prioridad_modelo(campanas_57: tuple) -> pd.DataFrame:
    if not campanas_57:
        return pd.DataFrame(columns=["idObligacion", "prioridad", "score_modelo"])
    filtro_sql = f"({', '.join(map(str, campanas_57))})"
    engine = create_engine(DB_CRM_SISTEMA)
    query = f"""
    SELECT
        obligacion.idObligacion,
        IFNULL(obligacion.prioridad, '') AS prioridad,
        IFNULL(obligacion.Score, '')     AS score_modelo
    FROM obligacion
    WHERE obligacion.campana_id IN {filtro_sql}
      AND obligacion.eliminado = 0
    """
    return pd.read_sql(query, engine)


# ─────────────────────────────────────────────
# PIPELINE PRINCIPAL (Orquestación)
# ─────────────────────────────────────────────
def main():
    # 0. Campañas vigentes (fresco, liviano)
    print("→ Cargando campañas vigentes...")
    df_cam = get_campanas(CARTERAS_ACTIVAS)
    if df_cam.empty:
        print("❌ No se encontraron campañas activas para las carteras indicadas. Deteniendo el proceso.")
        sys.exit(1)
    campanas_activas = tuple(df_cam["idCampana"].tolist())
    print(f"   Campañas activas: {campanas_activas}")
    print(df_cam.to_string(index=False))

    # 1. Teléfonos + clientes — desde base mensual ya cruzada
    print(f"\n→ Leyendo base mensual de teléfonos: {nombre_base}")
    df = cargar_base_telefonos()
    print(f"   {len(df)} registros cargados desde el Excel base")

    # 2. Gestiones (siempre frescas)
    print("→ Cargando gestiones...")
    df_ges = get_gestiones(campanas_activas)
    print(f"   {len(df_ges)} clientes con gestiones")

    # ── Merge: base de teléfonos + gestiones
    df["Doc_Cartera"]     = df["Doc_Cartera"].astype(str).str.strip()
    df_ges["Doc_Cartera"] = df_ges["Doc_Cartera"].astype(str).str.strip()
    df = df.merge(df_ges, on="Doc_Cartera", how="left")

    # 2b. Prioridad y score del modelo (solo cartera 57)
    print("→ Cargando prioridad y score del modelo Cartera_A (cartera 57)...")
    campanas_57 = tuple(df_cam.loc[df_cam["idCartera"] == 57, "idCampana"].tolist())
    df_pri = get_prioridad_modelo(campanas_57)
    df_pri = df_pri.drop_duplicates("idObligacion")
    # mismo tipo en ambos lados (el Excel puede leer el id como decimal)
    df["idObligacion"] = pd.to_numeric(df["idObligacion"], errors="coerce").astype("Int64")
    df_pri["idObligacion"] = pd.to_numeric(df_pri["idObligacion"], errors="coerce").astype("Int64")
    for c in ("prioridad", "score_modelo"):
        if c in df.columns:
            df = df.drop(columns=c)
    df = df.merge(df_pri, on="idObligacion", how="left")
    df[["prioridad", "score_modelo"]] = df[["prioridad", "score_modelo"]].fillna("")
    con_valor = (df.loc[df["idCartera"] == 57, "prioridad"] != "").sum() if "idCartera" in df.columns else (df["prioridad"] != "").sum()
    print(f"   {con_valor} filas de la cartera 57 con prioridad del modelo")
    # ── Cantidad de números por cliente (se repite en cada fila del cliente) ──
    df["CantNumeros"] = df.groupby("Doc_Cartera")["Numero"].transform("nunique")

    print(f"\n→ Base final: {len(df)} filas | {df['idObligacion'].nunique()} obligaciones únicas")

    # ── Columnas calculadas ──
    df["fecha_vencimiento"] = pd.to_datetime(df["fecha_vencimiento"], errors="coerce")
    df["anio_castigo"] = df["fecha_vencimiento"].dt.year
    hoy = datetime.today()

    df["edad"] = hoy.year - df["FechaNacimiento"].dt.year - (
    (hoy.month < df["FechaNacimiento"].dt.month) |
    ((hoy.month == df["FechaNacimiento"].dt.month) &
     (hoy.day < df["FechaNacimiento"].dt.day)))
    # Supongamos que tu DataFrame ya está cargado como df
    # Convertir la columna a datetime
    df["FechaPrimerAct"] = pd.to_datetime(df["FechaPrimerAct"], errors="coerce")

    # Ahora sí puedes extraer el año
    df["Anio_telf"] = df["FechaPrimerAct"].dt.year


    condiciones = [
        (df["TotalCapital"] <= 500),
        (df["TotalCapital"] <= 1000),
        (df["TotalCapital"] <= 3000),
        (df["TotalCapital"] <= 5000),
        (df["TotalCapital"] <= 15000),
    ]
    categorias = [
        "1.- [0 - 500]",
        "2.- [501 - 1000]",
        "3.- [1001 - 3000]",
        "4.- [3001 - 5000]",
        "5.- [5001 - 15000]",
    ]
    df["RangoCapital"] = np.select(condiciones, categorias, default="6.- [+15000]")

    df = df.sort_values(by=["RangoCapital", "TotalCapital"], ascending=[False, False])

    for col in ["MejorCodigo", "UltimoCodigo"]:
        if col in df.columns:
            df[col] = df[col].replace("", pd.NA).fillna(1157)

    # ── Orden final de columnas ──
    cols_orden = [
        "idObligacion", "Doc_Cartera","Gestor_id","Operador_id","producto","moneda","nrooperacion","operacion","NombreDeudor", "Nombre",
        "Cartera", "Mes", "desc_campania", "monto_campania",
        "TotalCapital", "TotalDeuda", "RangoCapital", "Sueldo", "Correo",
        "Numero","observacion", "tipoCtobusqueda",
        "MejorEstadoContacto", "MejorCodigoGestion", "MejorResultadoGestion",
        "NroGest_CallTel", "plan_regulador", "fecha_vencimiento", "anio_castigo",
        "MejorCodigo", "UltimoCodigo", "FechaUltimaGestion", "NroGestiones","Tipo_InicioGestion","IdSegmento",
        "campana_id","idTelefono","idCartera","cosecha","Anio_telf","CantNumeros","edad",
        "prioridad", "score_modelo"
    ]
    cols_finales = [c for c in cols_orden if c in df.columns]
    df = df[cols_finales]

    # --- GUARDADO DEL ARCHIVO CSV ---
    try:
        ruta_destino = sys.argv[1]
    except IndexError:
        print("❌ Error: No se proporcionó la ruta de destino. Ejecuta este script desde el archivo maestro.")
        sys.exit(1)

    # OJO: el nombre del archivo NO debe contener 'alarma' ni 'pago',
    # porque el dashboard usa esas palabras para detectar esos otros archivos.
    nombre_archivo = "telefono_manejo.csv"
    ruta_completa = os.path.join(ruta_destino, nombre_archivo)

    df.to_csv(ruta_completa, index=False, encoding="utf-8-sig")

    print(f"✅ Filtrado completado: solo números válidos guardados en {ruta_completa}")


if __name__ == "__main__":
    main()