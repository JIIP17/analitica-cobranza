import os
import sys
import time
import pandas as pd
from sqlalchemy import text
from db_config import get_engine
from db_config import get_data_root

# ---------------------------------------------------------------------------
# CONEXION
# ---------------------------------------------------------------------------
ENGINE = get_engine(
    pool_pre_ping=True,
    pool_recycle=3600,
    connect_args={"connect_timeout": 30},
)

# ---------------------------------------------------------------------------
# CONFIGURACION
# ---------------------------------------------------------------------------
RUTA_DESTINO_MANUAL = os.path.join(get_data_root(), "Asignaciones")
CARTERAS_MANUAL = "19"
CODIGOS_CANCELO = ("1111",)

if len(sys.argv) > 2:
    ruta_destino = sys.argv[1]
    carteras_str = sys.argv[2]
else:
    ruta_destino = RUTA_DESTINO_MANUAL
    carteras_str = CARTERAS_MANUAL

try:
    CARTERAS_ACTIVAS = tuple(int(c.strip()) for c in carteras_str.split(","))
except Exception as e:
    print(f"[X] Error al leer las carteras: {e}")
    sys.exit(1)

# ---------------------------------------------------------------------------
# HELPERS
# ---------------------------------------------------------------------------
def _lista_int(valores) -> str:
    return ", ".join(str(int(v)) for v in valores)

def soporta_window_functions() -> bool:
    with ENGINE.connect() as conn:
        version = conn.execute(text("SELECT VERSION()")).scalar() or ""
    try:
        mayor, menor = (int(x) for x in version.split(".")[:2])
    except Exception:
        return False
    if "mariadb" in version.lower():
        return (mayor, menor) >= (10, 2)
    return mayor >= 8

# ---------------------------------------------------------------------------
# CONSULTAS LIVIANAS (resolucion de IDs)
# ---------------------------------------------------------------------------
def get_resultados_cancelo(codigos=CODIGOS_CANCELO) -> list:
    marcadores = ", ".join(f"'{c}'" for c in codigos)
    query = f"SELECT idResultado FROM resultado WHERE codigo IN ({marcadores})"
    with ENGINE.connect() as conn:
        return [row[0] for row in conn.execute(text(query))]

def get_campanas_activas(carteras: tuple) -> pd.DataFrame:
    query = f"""
    SELECT
        ca.idCampana,
        ca.Cartera_id AS idCartera,
        c.nombre      AS Cartera,
        ca.nombre     AS Mes
    FROM campana ca
    INNER JOIN cartera c ON ca.Cartera_id = c.idCartera
    WHERE ca.Cartera_id IN ({_lista_int(carteras)})
      AND ca.activo = 1
      AND ca.eliminado = 0
    """
    return pd.read_sql(text(query), ENGINE)

# ---------------------------------------------------------------------------
# CONSULTA PRINCIPAL
# ---------------------------------------------------------------------------
SELECT_BASE = """
    o.idObligacion,
    o.Deudor_id,
    d.documento     AS DNI,
    o.nrooperacion  AS NROOPERACION,
    o.operacion     AS OPERACION,
    o.Capital,
    o.deuda_total   AS TotalDeuda,
    o.campana_id
"""

def query_cancelos_window(campanas, resultados, cartera_id) -> str:
    return f"""
    SELECT
        {SELECT_BASE},
        ult.fecha_gestion AS FECHA,
        ult.observaciones AS Observaciones,
        c_gestion.nombre  AS CAMPANADELCODIGO,
        (
            SELECT p.nrooperacion
            FROM pago p
            WHERE p.Deudor_id = o.Deudor_id
              AND p.nrooperacion = o.nrooperacion
              AND p.fecha_pago >= ult.fecha_gestion - INTERVAL 30 DAY
              AND p.fecha_pago <= ult.fecha_gestion + INTERVAL 30 DAY
              AND p.eliminado = 0
            LIMIT 1
        ) AS NROOPERACION_PAGO
    FROM (
        SELECT t.Deudor_id, t.fecha_gestion, t.observaciones, t.Campana_id
        FROM (
            SELECT
                g.Deudor_id,
                g.fecha_gestion,
                g.observaciones,
                g.Campana_id,
                ROW_NUMBER() OVER (
                    PARTITION BY g.Deudor_id
                    ORDER BY g.fecha_gestion DESC
                ) AS rn
            FROM gestion g
            INNER JOIN campana cg_interno ON cg_interno.idCampana = g.Campana_id
            WHERE g.Resultado_id IN ({_lista_int(resultados)})
              AND g.eliminado = 0
              AND cg_interno.Cartera_id = {int(cartera_id)}
              AND cg_interno.idCampana NOT IN ({_lista_int(campanas)})
        ) t
        WHERE t.rn = 1
    ) ult
    INNER JOIN obligacion o
            ON o.Deudor_id  = ult.Deudor_id
           AND o.campana_id IN ({_lista_int(campanas)})
           AND o.activo     = 1
           AND o.eliminado  = 0
           AND (ult.observaciones LIKE CONCAT('%%', o.nrooperacion, '%%') 
                OR EXISTS (
                    SELECT 1 FROM pago p
                    WHERE p.Deudor_id = o.Deudor_id
                      AND p.nrooperacion = o.nrooperacion
                      AND p.fecha_pago >= ult.fecha_gestion - INTERVAL 30 DAY
                      AND p.fecha_pago <= ult.fecha_gestion + INTERVAL 30 DAY
                      AND p.eliminado = 0
                )
           )
    INNER JOIN deudor d ON d.idDeudor = o.Deudor_id
    LEFT JOIN campana c_gestion ON c_gestion.idCampana = ult.Campana_id
    """

def query_cancelos_legacy(campanas, resultados, cartera_id) -> str:
    res = _lista_int(resultados)
    return f"""
    SELECT
        {SELECT_BASE},
        mx.FECHA          AS FECHA,
        g2.observaciones  AS Observaciones,
        c_gestion.nombre  AS CAMPANADELCODIGO,
        (
            SELECT p.nrooperacion
            FROM pago p
            WHERE p.Deudor_id = o.Deudor_id
              AND p.nrooperacion = o.nrooperacion
              AND p.fecha_pago >= mx.FECHA - INTERVAL 30 DAY
              AND p.fecha_pago <= mx.FECHA + INTERVAL 30 DAY
              AND p.eliminado = 0
            LIMIT 1
        ) AS NROOPERACION_PAGO
    FROM (
        SELECT g.Deudor_id, MAX(g.fecha_gestion) AS FECHA
        FROM gestion g
        INNER JOIN campana cg_interno ON cg_interno.idCampana = g.Campana_id
        WHERE g.Resultado_id IN ({res})
          AND g.eliminado = 0
          AND cg_interno.Cartera_id = {int(cartera_id)}
          AND cg_interno.idCampana NOT IN ({_lista_int(campanas)})
        GROUP BY g.Deudor_id
    ) mx
    INNER JOIN obligacion o
            ON o.Deudor_id  = mx.Deudor_id
           AND o.campana_id IN ({_lista_int(campanas)})
           AND o.activo     = 1
           AND o.eliminado  = 0
           AND (g2.observaciones LIKE CONCAT('%%', o.nrooperacion, '%%') 
                OR EXISTS (
                    SELECT 1 FROM pago p
                    WHERE p.Deudor_id = o.Deudor_id
                      AND p.nrooperacion = o.nrooperacion
                      AND p.fecha_pago >= mx.FECHA - INTERVAL 30 DAY
                      AND p.fecha_pago <= mx.FECHA + INTERVAL 30 DAY
                      AND p.eliminado = 0
                )
           )
    INNER JOIN deudor d ON d.idDeudor = o.Deudor_id
    LEFT JOIN gestion g2
           ON g2.Deudor_id    = mx.Deudor_id
          AND g2.fecha_gestion = mx.FECHA
          AND g2.Resultado_id IN ({res})
          AND g2.eliminado    = 0
    LEFT JOIN campana c_gestion ON c_gestion.idCampana = g2.Campana_id
    """

def get_cancelos(campanas: tuple, resultados: list, cartera_id: int, usar_window: bool) -> pd.DataFrame:
    if not campanas or not resultados:
        return pd.DataFrame()
    query = (
        query_cancelos_window(campanas, resultados, cartera_id)
        if usar_window
        else query_cancelos_legacy(campanas, resultados, cartera_id)
    )
    return pd.read_sql(text(query), ENGINE)

# ---------------------------------------------------------------------------
# PROCESAMIENTO
# ---------------------------------------------------------------------------
def guardar(df: pd.DataFrame, ruta_destino: str, nombre_cartera: str) -> None:
    nombre_limpio = str(nombre_cartera)
    for ch in ["\\", "/", ":", "*", "?", '"', "<", ">", "|", " "]:
        nombre_limpio = nombre_limpio.replace(ch, "_")

    base = os.path.join(ruta_destino, f"CancelosAnteriores_Cartera{nombre_limpio}")

    if len(df) > 200_000:
        df.to_csv(f"{base}.csv", index=False, encoding="utf-8-sig")
        print(f"  [OK] Guardado: {len(df):,} registros en CSV (volumen alto)")
        return

    try:
        df.to_excel(f"{base}.xlsx", index=False, engine="openpyxl")
        print(f"  [OK] Guardado: {len(df):,} registros en Excel")
    except Exception as e:
        df.to_csv(f"{base}.csv", index=False, encoding="utf-8-sig")
        print(f"  [OK] Guardado: {len(df):,} registros en CSV (Error Excel: {e})")

def procesar_cartera(cartera_id: int, ruta_destino: str,
                     resultados: list, usar_window: bool) -> None:
    start = time.time()
    print("\n==========================================")
    print(f"Iniciando procesamiento para cartera: {cartera_id}")

    df_cam = get_campanas_activas((cartera_id,))
    if df_cam.empty:
        print("  [X] No se encontraron campanias activas para esta cartera.")
        return

    campanas = tuple(df_cam["idCampana"].tolist())
    nombre_cartera = df_cam["Cartera"].iloc[0]
    print(f"  [INFO] Campanias activas ({len(campanas)}): {campanas}")

    print("  > Cruzando obligaciones activas contra historial de cancelos (de la misma cartera)...")
    df_final = get_cancelos(campanas, resultados, cartera_id, usar_window)

    if df_final.empty:
        print("  [OK] Ningun cliente activo tiene registro historico de 'Cancelo deuda'.")
        print(f"  [TIEMPO] Finalizado en {time.time() - start:.2f} s.")
        return

    print(f"  [INFO] {df_final['Deudor_id'].nunique():,} clientes ya habian cancelado "
          f"({len(df_final):,} obligaciones).")

    df_final = df_final.merge(
        df_cam[["idCampana", "Cartera", "Mes"]],
        left_on="campana_id",
        right_on="idCampana",
        how="left",
    )

    df_final["MEJORCODIGO"] = ",".join(CODIGOS_CANCELO)
    df_final["Campana_Actual"] = df_final["Mes"]
    df_final.rename(columns={"CAMPANADELCODIGO": "CAMPAÑADELCODIGO"}, inplace=True)

    # DNI NROOPERACION OPERACION CAMPAÑADELCODIGO FECHA MEJORCODIGO Campana_Actual Cartera  Capital TotalDeuda Observaciones
    cols_orden = [
        "DNI", "NROOPERACION", "OPERACION", "CAMPAÑADELCODIGO", "FECHA",
        "MEJORCODIGO", "Campana_Actual", "NROOPERACION_PAGO", "Cartera", "Capital", "TotalDeuda", "Observaciones"
    ]
    df_final = df_final[[c for c in cols_orden if c in df_final.columns]]

    guardar(df_final, ruta_destino, nombre_cartera)
    print(f"  [TIEMPO] Finalizado en {time.time() - start:.2f} s.")

def main() -> None:
    total_start = time.time()
    print(f"Iniciando proceso para las carteras: {CARTERAS_ACTIVAS}")

    resultados = get_resultados_cancelo()
    if not resultados:
        print(f"[X] No existe resultado con codigo en {CODIGOS_CANCELO}.")
        sys.exit(1)
    print(f"[INFO] Resultado_id para cancelo: {resultados}")

    usar_window = soporta_window_functions()
    print(f"[INFO] Window functions: {'si' if usar_window else 'no (modo legacy)'}")

    for c_id in CARTERAS_ACTIVAS:
        procesar_cartera(c_id, ruta_destino, resultados, usar_window)

    print("\n==========================================")
    print(f"[OK] PROCESO TOTAL FINALIZADO EN {time.time() - total_start:.2f} s.")
    print("==========================================\n")

if __name__ == "__main__":
    main()
