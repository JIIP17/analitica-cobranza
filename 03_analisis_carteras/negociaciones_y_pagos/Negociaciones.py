import pandas as pd
import numpy as np
from db_config import get_engine
import sys
import os
import time
from db_config import get_data_root

# ─────────────────────────────────────────────
# CONFIGURACIÓN (MANUAL O POR ARGUMENTOS)
# ─────────────────────────────────────────────
RUTA_DESTINO_MANUAL = os.path.join(get_data_root(), "Negociaciones")
CARTERAS_MANUAL = "19,50"

if len(sys.argv) > 2:
    ruta_destino = sys.argv[1]
    carteras_str = sys.argv[2]
else:
    ruta_destino = RUTA_DESTINO_MANUAL
    carteras_str = CARTERAS_MANUAL

try:
    CARTERAS_ACTIVAS = tuple(map(int, carteras_str.split(',')))
except Exception as e:
    print(f"❌ Error al leer las carteras: {e}")
    sys.exit(1)

# Diccionario de MejorCodigo
DICT_MEJOR_CODIGO = {
    1114: "Recordatorio de pago",
    1115: "Compromiso de pago",
    1116: "Posible pago",
    1117: "En negociación",
    1118: "Dificultad de pago",
    1119: "Compromiso de asistencia"
}

# El nombre del asesor ahora se obtiene dinámicamente de la BD (tabla campana_gestor -> persona)

def get_campanas(carteras: tuple) -> pd.DataFrame:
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

def get_clientes(campanas: tuple, documentos: tuple) -> pd.DataFrame:
    if not documentos:
        return pd.DataFrame()
        
    filtro_sql = f"({', '.join(map(str, campanas))})"
    docs_sql = f"({', '.join(repr(str(d)) for d in documentos)})"
    
    engine = get_engine()
    query = f"""
    SELECT
        obligacion.idObligacion,
        obligacion.deudor_id,
        CONCAT('X', deudor.documento) AS Doc_Cartera,
        obligacion.Operador_id,
        obligacion.producto,
        obligacion.moneda,
        obligacion.nrooperacion,
        obligacion.operacion,
        deudor.razon_social        AS NombreDeudor,
        deudor.sueldo              AS Sueldo,
        obligacion.campana_id,
        obligacion.desc_campania,
        obligacion.monto_campania,
        ROUND(
            IF(obligacion.moneda='S', obligacion.Capital, obligacion.Capital * 3.5)
        , 2)                       AS TotalCapital,
        ROUND(
            IF(obligacion.moneda='S', obligacion.deuda_total, obligacion.deuda_total * 3.5)
        , 2)                       AS TotalDeuda,
        obligacion.IdSegmento,
        obligacion.fecha_vencimiento,
        CASE
            WHEN obligacion.Tipo_InicioGestion = 0 THEN 'Ilocalizado'
            WHEN obligacion.Tipo_InicioGestion = 1 THEN 'Seguimiento'
            WHEN obligacion.Tipo_InicioGestion = 2 THEN 'Prob. Pago'
            WHEN obligacion.Tipo_InicioGestion = 3 THEN 'Convenio'
            ELSE '-'
        END AS Tipo_InicioGestion,
        MAX(oc.FechComp)           AS FechaCompra,
        persona.primer_nombre      AS Asesor
    FROM obligacion
    INNER JOIN deudor ON deudor.idDeudor = obligacion.Deudor_id
    LEFT JOIN obligacioncartera oc
        ON oc.NroOperacion = obligacion.nrooperacion
    LEFT JOIN campana_gestor cg 
        ON cg.Campana_id = obligacion.campana_id 
       AND cg.Operador_id = obligacion.Operador_id
    LEFT JOIN persona
        ON persona.idPersona = cg.Persona_id
    WHERE obligacion.eliminado = 0
      AND obligacion.activo    = 1
      AND obligacion.campana_id IN {filtro_sql}
      AND deudor.documento IN {docs_sql}
    GROUP BY
        obligacion.idObligacion,
        obligacion.deudor_id,
        deudor.documento,
        obligacion.Operador_id,
        persona.primer_nombre,
        obligacion.producto,
        obligacion.moneda,
        obligacion.nrooperacion,
        obligacion.operacion,
        deudor.razon_social,
        deudor.sueldo,
        obligacion.campana_id,
        obligacion.desc_campania,
        obligacion.monto_campania,
        TotalCapital,
        TotalDeuda,
        obligacion.IdSegmento,
        obligacion.fecha_vencimiento,
        obligacion.Tipo_InicioGestion
    """
    return pd.read_sql(query, engine)

def get_gestiones(campanas: tuple) -> pd.DataFrame:
    filtro_sql = f"({', '.join(map(str, campanas))})"
    engine = get_engine()
    query = f"""
    SELECT
        CONCAT('X', deudor.documento) AS Doc_Cartera,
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

def procesar_cartera(cartera_id, ruta_destino):
    start_time = time.time()
    print(f"\n==========================================")
    print(f"Iniciando procesamiento para cartera: {cartera_id}")
    
    df_cam = get_campanas((cartera_id,))
    if df_cam.empty:
        print("  [X] No se encontraron campañas activas para esta cartera. Saltando.")
        return
        
    campanas_activas = tuple(df_cam["idCampana"].tolist())
    nombre_cartera = df_cam["Cartera"].iloc[0]
    print(f"  [INFO] Campañas activas ({len(campanas_activas)}): {campanas_activas}")
    
    print("  > Cargando gestiones...")
    df_ges = get_gestiones(campanas_activas)
    
    valid_codes = [1114, 1115, 1116, 1117, 1118, 1119]
    df_ges["MejorCodigo"] = pd.to_numeric(df_ges["MejorCodigo"], errors="coerce")
    df_ges = df_ges[df_ges["MejorCodigo"].isin(valid_codes)].copy()
    
    if df_ges.empty:
        print("  [OK] No se encontraron clientes con los códigos objetivo (1114-1119).")
        elapsed = time.time() - start_time
        print(f"  [TIEMPO] Finalizado en {elapsed:.2f} segundos.")
        return
        
    df_ges["Doc_Cartera"] = df_ges["Doc_Cartera"].astype(str).str[1:]
    documentos_objetivo = tuple(df_ges["Doc_Cartera"].unique())
    print(f"  [INFO] {len(documentos_objetivo)} clientes con MejorCodigo objetivo")
    
    print("  > Cargando clientes/obligaciones para los documentos filtrados...")
    df_cli = get_clientes(campanas_activas, documentos_objetivo)
    
    if df_cli.empty:
        print("  [OK] No se encontraron obligaciones para estos clientes.")
        elapsed = time.time() - start_time
        print(f"  [TIEMPO] Finalizado en {elapsed:.2f} segundos.")
        return
        
    df_cli["Doc_Cartera"] = df_cli["Doc_Cartera"].astype(str).str[1:]
    
    # INNER JOIN 
    df = df_cli.merge(df_ges, on="Doc_Cartera", how="inner")
    
    # Merge campanas
    df = df.merge(
        df_cam[["idCampana", "idCartera", "Cartera", "Mes"]],
        left_on="campana_id",
        right_on="idCampana",
        how="left"
    )
    
    # Columnas adicionales calculadas
    df["ResultadoNegociación"] = df["MejorCodigo"].map(DICT_MEJOR_CODIGO)
    df["MejorCodigoGestion"] = df["MejorCodigo"]
    df["MejorResultadoGestion"] = df["ResultadoNegociación"]
    df["campana"] = df["desc_campania"]
    
    # El Asesor ya viene en la consulta de BD
    df["Asesor"] = df["Asesor"].fillna("Sin Asesor")
    
    df["fecha_vencimiento"] = pd.to_datetime(df["fecha_vencimiento"], errors="coerce")
    df["anio_castigo"] = df["fecha_vencimiento"].dt.year
    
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
    
    cols_orden = [
        "Doc_Cartera", "Asesor", "producto", "moneda", "NombreDeudor",
        "Cartera", "Mes", "desc_campania", "monto_campania",
        "TotalCapital", "TotalDeuda", "RangoCapital", "MejorResultadoGestion",
        "anio_castigo", "FechaUltimaGestion", "NroGestiones", "Tipo_InicioGestion"
    ]
    
    cols_finales = [c for c in cols_orden if c in df.columns]
    df = df[cols_finales]
    
    # Limpiar el nombre de posibles caracteres problemáticos para rutas
    nombre_limpio = str(nombre_cartera)
    for ch in ['\\', '/', ':', '*', '?', '"', '<', '>', '|', ' ']:
        nombre_limpio = nombre_limpio.replace(ch, '_')
        
    nombre_archivo = f"Negociaciones_{nombre_limpio}.csv"
    ruta_completa = os.path.join(ruta_destino, nombre_archivo)
    
    df.to_csv(ruta_completa, index=False, encoding="utf-8-sig")
    print(f"  [OK] Guardado: {len(df):,} registros en {nombre_archivo}")
    
    elapsed = time.time() - start_time
    print(f"  [TIEMPO] Finalizado en {elapsed:.2f} segundos.")

def main():
    total_start = time.time()
    
    print(f"Iniciando proceso para las carteras: {CARTERAS_ACTIVAS}")
    for c_id in CARTERAS_ACTIVAS:
        procesar_cartera(c_id, ruta_destino)
        
    total_elapsed = time.time() - total_start
    print(f"\n==========================================")
    print(f"[OK] PROCESO TOTAL FINALIZADO EN {total_elapsed:.2f} segundos.")
    print(f"==========================================\n")

if __name__ == "__main__":
    main()
